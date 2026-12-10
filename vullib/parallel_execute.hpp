#pragma once

#include <algorithm>
#include <array>
#include <condition_variable>
#include <cstdlib>
#include <exception>
#include <functional>
#include <mutex>
#include <span>
#include <thread>
#include <utility>
#include <vector>

namespace vulstorage {
namespace detail {

class ExecuteWorkers {
    using Job = std::function<void()>;
    std::mutex batch_mutex_;
    std::mutex jobs_mutex_;
    std::condition_variable ready_;
    std::condition_variable finished_;
    std::span<const Job> jobs_;
    std::span<std::exception_ptr> errors_;
    size_t next_ = 0;
    size_t remaining_ = 0;
    bool stopping_ = false;
    std::vector<std::jthread> workers_;

    void work() {
        in_worker = true;
        std::unique_lock lock(jobs_mutex_);
        while (true) {
            ready_.wait(lock, [&] { return stopping_ || next_ < jobs_.size(); });
            if (stopping_) return;
            const size_t slot = next_++;
            lock.unlock();
            try {
                jobs_[slot]();
            } catch (...) {
                errors_[slot] = std::current_exception();
            }
            lock.lock();
            if (--remaining_ == 0) finished_.notify_one();
        }
    }

    void stop() {
        {
            std::lock_guard lock(jobs_mutex_);
            stopping_ = true;
        }
        ready_.notify_all();
    }

public:
    static inline thread_local bool in_worker = false;

    explicit ExecuteWorkers(size_t count) {
        try {
            for (size_t i = 0; i < count; ++i) workers_.emplace_back([this] { work(); });
        } catch (...) {
            stop();
            throw;
        }
    }
    ~ExecuteWorkers() { stop(); }

    void execute(std::span<const Job> batch, std::span<std::exception_ptr> errors) {
        std::lock_guard one_batch(batch_mutex_);
        std::unique_lock lock(jobs_mutex_);
        jobs_ = batch;
        errors_ = errors;
        next_ = 0;
        remaining_ = batch.size();
        ready_.notify_all();
        finished_.wait(lock, [&] { return remaining_ == 0; });
        jobs_ = {};
        errors_ = {};
        next_ = 0;
    }
};

inline size_t simulationWorkers() {
    static const size_t count = [] {
        if (std::getenv("VUL_PIPELINE_TASK_TRACE")) return size_t{1};
        const char* var = std::getenv("VUL_SIM_WORKERS");
        if (!var || *var < '1' || *var > '9') return size_t{1};
        char* end = nullptr;
        const auto requested = std::strtoul(var, &end, 10);
        if (*end) return size_t{1};
        const auto available = std::max(2u, std::thread::hardware_concurrency());
        return static_cast<size_t>(std::min<unsigned long>(requested, available));
    }();
    return count;
}

inline ExecuteWorkers& simulationExecutor() {
    static ExecuteWorkers executor(simulationWorkers());
    return executor;
}

} // namespace detail

template<class... Actions>
void parallelExecute(Actions&&... actions) {
    if (detail::ExecuteWorkers::in_worker || detail::simulationWorkers() < 2) {
        (actions(), ...);
        return;
    }
    std::array<std::function<void()>, sizeof...(Actions)> jobs{std::forward<Actions>(actions)...};
    std::array<std::exception_ptr, sizeof...(Actions)> errors{};
    detail::simulationExecutor().execute(jobs, errors);
    for (const auto& error : errors) if (error) std::rethrow_exception(error);
}

} // namespace vulstorage
