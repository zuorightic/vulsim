// Single-worker microbenchmark for the runtime used by vulsimgen.
#include <pipeline_task.hpp>

#include <algorithm>
#include <array>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <new>
#include <vector>

namespace {

using vulstorage::PipelineRequest;
using vulstorage::PipelineTask;
using vulstorage::PipelineTaskQueue;

using vulstorage::PipelineTaskMetrics;
struct FrameStats {
    size_t count = 0;
    size_t live = 0;
    size_t peak = 0;
    size_t bytes = 0;
    std::vector<uintptr_t> heap_pages;
};
FrameStats* tracking = nullptr;

} // namespace

void* operator new(size_t size) {
    if (size == 0) size = 1;
    void* memory = std::malloc(size);
    if (!memory) throw std::bad_alloc();
    if (tracking) {
        ++tracking->count;
        tracking->bytes += size;
        tracking->peak = std::max(tracking->peak, ++tracking->live);
        constexpr uintptr_t page_bytes = 4096;
        const auto address = reinterpret_cast<uintptr_t>(memory);
        const auto first_page = address / page_bytes;
        const auto last_page = (address + size - 1) / page_bytes;
        if (tracking->heap_pages.capacity() - tracking->heap_pages.size() <= last_page - first_page)
            std::abort();
        for (auto page = first_page; page <= last_page; ++page)
            tracking->heap_pages.push_back(page);
    }
    return memory;
}

void operator delete(void* memory) noexcept {
    if (memory && tracking) --tracking->live;
    std::free(memory);
}

void operator delete(void* memory, size_t) noexcept { ::operator delete(memory); }

namespace {

struct Input {
    uint32_t value = 0;
    bool valid = false;
};

struct Event {
    uint64_t cycle;
    char kind;
    uint32_t value;
    bool operator==(const Event&) const = default;
};

struct Result {
    uint64_t values = 0;
    uint64_t req1_edges = 0;
    uint64_t req2_edges = 0;
    bool operator==(const Result&) const = default;
};

struct Observer {
    Result result;
    std::vector<Event>* events = nullptr;

    void record(uint64_t cycle, char kind, uint32_t value) {
        if (kind == 'a') result.req1_edges += value * cycle;
        if (kind == 'b') result.req2_edges += value * cycle;
        if (kind == 'o') result.values += value;
        if (events) events->push_back({cycle, kind, value});
    }
};

[[gnu::noinline]] uint32_t respond(uint32_t input) { return 3u * input + 11u; }

Result ordinary(const std::vector<Input>& inputs) {
    Result result;
    for (const auto& input : inputs) if (input.valid) result.values += respond(input.value);
    return result;
}

template<size_t Latency>
Result manual(const std::vector<Input>& inputs, std::vector<Event>* events = nullptr) {
    Observer observer{{}, events};
    std::array<Input, Latency> slots{};
    for (size_t cycle = 0; cycle < inputs.size() + Latency - 1; ++cycle) {
        const auto input = cycle < inputs.size() ? inputs[cycle] : Input{};
        const size_t head = cycle % Latency;
        auto& due = slots[(head + 1) % Latency];
        if (due.valid) observer.record(cycle, 'b', due.value);
        slots[head] = input.valid ? Input{respond(input.value), true} : Input{};
        if (input.valid) observer.record(cycle, 'a', slots[head].value);
        if (due.valid) observer.record(cycle, 'o', due.value);
    }
    return observer.result;
}

template<size_t Latency>
struct Scope {
    [[gnu::noinline]] PipelineTask compute(Observer& observer, uint32_t& output,
                                          uint32_t input, uint64_t cycle) {
#ifdef VUL_BENCHMARK_DIRECT_REQUEST
        const uint32_t value = respond(input);
        observer.record(cycle, 'a', value);
#else
        uint32_t value = 0;
        co_await PipelineRequest{cycle, "benchmark req1", [&] {
            value = respond(input);
            observer.record(cycle, 'a', value);
        }};
#endif
        co_await PipelineRequest{cycle + Latency - 1, "benchmark req2", [&] {
            observer.record(cycle + Latency - 1, 'b', value);
        }};
        output = value;
    }
};

template<size_t Latency, bool Measure = false>
Result coroutine(const std::vector<Input>& inputs, std::vector<Event>* events = nullptr,
                 PipelineTaskMetrics* metrics = nullptr) {
    Observer observer{{}, events};
    PipelineTaskQueue<Scope<Latency>, uint32_t, Latency, Measure> queue("benchmark");
    for (size_t cycle = 0; cycle < inputs.size() + Latency - 1; ++cycle) {
        queue.execute(cycle < inputs.size() && inputs[cycle].valid,
            [&](auto& scope, uint32_t& output, uint64_t start) {
                return scope.compute(observer, output, inputs[cycle].value, start);
            }, [&](const uint32_t* output) {
                if (output) observer.record(cycle, 'o', *output);
            });
        queue.commit();
    }
    if constexpr (Measure) *metrics = queue.metrics();
    return observer.result;
}

[[gnu::noinline]] PipelineTask oneSuspension(uint64_t& count) {
    co_await PipelineRequest{1, "benchmark suspension", [&] { ++count; }};
}

PipelineTask joinWakeCycle(uint64_t start, std::vector<uint64_t>& order) {
    if (start == 0) co_await PipelineRequest{2, "reschedule older task", [] {}};
    co_await PipelineRequest{5, "common wake cycle", [&] { order.push_back(start); }};
}

bool checkWakeOrder() {
    struct Body {};
    PipelineTaskQueue<Body, unsigned, 16> queue("wake order");
    std::vector<uint64_t> order;
    auto run = [&](unsigned cycles) {
        for (unsigned cycle = 0; cycle < cycles; ++cycle) {
            queue.execute(cycle < 2, [&](Body&, unsigned&, uint64_t start) {
                return joinWakeCycle(start, order);
            }, [](const unsigned*) {});
            queue.commit();
        }
    };
    // Both tasks are waiting in the same bucket when reset clears it.
    run(3);
    if (!order.empty()) return false;
    queue.reset();
    run(18);
    return order == std::vector<uint64_t>{0, 1};
}

template<class Run>
double timePerInstance(size_t count, Run&& run) {
    const auto start = std::chrono::steady_clock::now();
    run();
    return std::chrono::duration<double, std::nano>(std::chrono::steady_clock::now() - start).count() / count;
}

} // namespace

template<size_t Latency>
bool benchmark(size_t count) {
    for (const unsigned valid_percent : {100u, 50u, 10u, 1u, 0u}) {
        std::vector<Input> inputs(count);
        uint32_t data = 31;
        uint32_t pattern = 0x18758327;
        for (auto& input : inputs) {
            data = data * 1664525u + 1013904223u;
            pattern ^= pattern << 13;
            pattern ^= pattern >> 17;
            pattern ^= pattern << 5;
            input = {data, pattern % 100 < valid_percent};
        }
        const size_t cycles = count + Latency - 1;
        Result direct, explicit_state, generated;
        const double plain_ns = timePerInstance(cycles, [&] { direct = ordinary(inputs); });
        const double manual_ns = timePerInstance(cycles, [&] { explicit_state = manual<Latency>(inputs); });
        const double coroutine_ns = timePerInstance(cycles, [&] { generated = coroutine<Latency>(inputs); });
        if (direct.values != generated.values || explicit_state != generated) return false;

        const auto accepted = std::count_if(inputs.begin(), inputs.end(), [](const auto& in) { return in.valid; });
        FrameStats frames;
        // At most two 4 KiB pages per frame in this workload. Reserve outside the allocator probe.
        frames.heap_pages.reserve(2 * accepted);
        PipelineTaskMetrics metrics;
#ifdef VUL_PIPELINE_FRAME_POOL
        auto* cache = vulstorage::detail::PipelineFramePool::current();
        cache->clear();
#endif
        tracking = &frames;
        generated = coroutine<Latency, true>(inputs, nullptr, &metrics);
        const auto cached = frames.live;
#ifdef VUL_PIPELINE_FRAME_POOL
        cache->clear();
#endif
        tracking = nullptr;
        if (frames.live != 0 || generated != explicit_state) return false;
        const auto block_bytes = frames.count ? frames.bytes / frames.count : 0;
        std::sort(frames.heap_pages.begin(), frames.heap_pages.end());
        const auto unique_pages = std::unique(frames.heap_pages.begin(), frames.heap_pages.end()) -
            frames.heap_pages.begin();

        std::vector<Event> expected, actual;
        expected.reserve(3 * accepted);
        actual.reserve(3 * accepted);
        manual<Latency>(inputs, &expected);
        coroutine<Latency>(inputs, &actual);
        if (actual != expected) return false;
        std::printf("%zu,%u,%zu,%lld,%.3f,%.3f,%.3f,%.3f,%llu,%llu,%zu,%zu,%zu,%zu,%zu,%zu\n",
                    Latency, valid_percent, cycles, static_cast<long long>(accepted), plain_ns, manual_ns,
                    coroutine_ns, 1000.0 / coroutine_ns,
                    static_cast<unsigned long long>(metrics.slots_checked),
                    static_cast<unsigned long long>(metrics.resumes), frames.count, frames.peak,
                    block_bytes, frames.peak * block_bytes, cached, static_cast<size_t>(unique_pages));
    }
    return true;
}

int main() {
    if (!checkWakeOrder()) {
        std::fputs("Transaction wake order or reset mismatch\n", stderr);
        return 1;
    }
    const size_t count = 200'000;
    std::puts("latency,valid_percent,cycles,accepted,ordinary_ns_cycle,manual_ns_cycle,coroutine_ns_cycle,"
              "coroutine_mcycle_s,slots_checked,task_resumes,heap_allocations,peak_heap_blocks,"
              "heap_block_bytes,peak_heap_bytes,cached_blocks_after_drain,distinct_heap_4k_pages");
    if (!benchmark<3>(count) || !benchmark<8>(count) || !benchmark<32>(count) || !benchmark<128>(count)) {
        std::fputs("Transaction benchmark trace mismatch\n", stderr);
        return 1;
    }

    uint64_t resumed = 0;
    const double create_ns = timePerInstance(count, [&] {
        for (size_t i = 0; i < count; ++i) { auto task = oneSuspension(resumed); }
    });
    const double resume_ns = timePerInstance(count, [&] {
        for (size_t i = 0; i < count; ++i) {
            auto task = oneSuspension(resumed);
            task.resume(0, nullptr, 0);
            task.resume(1, nullptr, 0);
        }
    });
    if (resumed != count) return 1;
    std::printf("ns/task create_destroy=%.2f create_suspend_resume_destroy=%.2f\n", create_ns, resume_ns);
}
