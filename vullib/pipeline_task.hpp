#pragma once

#include <array>
#include <coroutine>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <stdexcept>
#include <string>
#include <utility>

namespace vulstorage {

class PipelineTask {
public:
    struct promise_type;
    using Handle = std::coroutine_handle<promise_type>;

    struct promise_type {
        uint64_t cycle = 0;
        uint64_t wake = 0;

        PipelineTask get_return_object() noexcept { return PipelineTask(Handle::from_promise(*this)); }
        std::suspend_always initial_suspend() noexcept { return {}; }
        std::suspend_always final_suspend() noexcept { return {}; }
        void return_void() noexcept {}
        void unhandled_exception() { throw; }
    };

    PipelineTask() = default;
    PipelineTask(const PipelineTask&) = delete;
    PipelineTask& operator=(const PipelineTask&) = delete;
    PipelineTask(PipelineTask&& other) noexcept : handle_(std::exchange(other.handle_, {})) {}
    PipelineTask& operator=(PipelineTask&& other) noexcept {
        std::swap(handle_, other.handle_);
        return *this;
    }
    ~PipelineTask() { if (handle_) handle_.destroy(); }

    bool pending() const noexcept { return bool(handle_); }

    void resume(uint64_t cycle) {
        if (!handle_ || cycle < handle_.promise().wake) return;
        handle_.promise().cycle = cycle;
        handle_.resume();
        if (handle_.done()) {
            handle_.destroy();
            handle_ = {};
        }
    }

private:
    explicit PipelineTask(Handle handle) noexcept : handle_(handle) {}
    Handle handle_{};
};

template<class Call>
struct PipelineRequest {
    uint64_t cycle;
    const char* location;
    Call call;

    bool await_ready() const noexcept { return false; }
    bool await_suspend(PipelineTask::Handle handle) const {
        auto& task = handle.promise();
        if (task.cycle > cycle)
            throw std::logic_error(std::string(location) + ": REQUEST reached after its fixed stage");
        task.wake = cycle;
        return task.cycle < cycle;
    }
    void await_resume() { call(); }
};

template<class Body, class Output, size_t Latency>
class PipelineTaskQueue {
    static_assert(Latency > 0);

    struct Instance {
        std::optional<Body> body;
        Output output{};
        PipelineTask task;
    };

    std::array<Instance, Latency> instances_{};
    uint64_t cycle_ = 0;
    size_t head_ = 0;
    bool executed_ = false;

public:
    void execute(bool valid, auto&& start, auto&& publish) {
        if (executed_) return;
        executed_ = true;
        if (valid) {
            auto& instance = instances_[head_];
            instance.output = {};
            instance.task = start(instance.body.emplace(), instance.output, cycle_);
        }
        // Run older instances first, using the same Execute cycle for every stage.
        for (size_t offset = 1; offset <= Latency; ++offset)
            instances_[(head_ + offset) % Latency].task.resume(cycle_);

        const auto& due = instances_[(head_ + 1) % Latency];
        if (due.task.pending()) throw std::logic_error("PIPELINE exceeded its declared latency");
        publish(due.body ? &due.output : nullptr);
    }

    void commit() {
        if (!executed_) return;
        head_ = (head_ + 1) % Latency;
        instances_[head_].body.reset();
        ++cycle_;
        executed_ = false;
    }

    void reset() {
        for (auto& instance : instances_) {
            instance.task = {};
            instance.body.reset();
        }
        cycle_ = 0;
        head_ = 0;
        executed_ = false;
    }
};

} // namespace vulstorage
