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

constexpr size_t latency = 3;
struct FrameStats {
    size_t count = 0;
    size_t live = 0;
    size_t peak = 0;
    size_t bytes = 0;
};
FrameStats* tracking = nullptr;

} // namespace

void* operator new(size_t size) {
    void* memory = std::malloc(size ? size : 1);
    if (!memory) throw std::bad_alloc();
    if (tracking) {
        ++tracking->count;
        tracking->bytes += size;
        tracking->peak = std::max(tracking->peak, ++tracking->live);
    }
    return memory;
}

void operator delete(void* memory) noexcept {
    if (memory && tracking) --tracking->live;
    std::free(memory);
}

void operator delete(void* memory, size_t) noexcept { ::operator delete(memory); }

namespace {

struct Result {
    uint64_t values = 0;
    uint64_t req1_edges = 0;
    uint64_t req2_edges = 0;
    bool operator==(const Result&) const = default;
};

[[gnu::noinline]] uint32_t respond(uint32_t input) { return 3u * input + 1u; }

Result ordinary(const std::vector<uint32_t>& inputs) {
    Result result;
    for (uint32_t input : inputs) result.values += respond(input) + 10u;
    return result;
}

Result manual(const std::vector<uint32_t>& inputs) {
    Result result;
    std::array<uint32_t, latency> slots{};
    for (size_t cycle = 0; cycle < inputs.size() + latency - 1; ++cycle) {
        if (cycle < inputs.size()) {
            slots[cycle % latency] = respond(inputs[cycle]) + 10u;
            result.req1_edges += slots[cycle % latency] * uint64_t{cycle};
        }
        if (cycle >= latency - 1) {
            const uint32_t output = slots[(cycle + 1) % latency];
            result.req2_edges += output * uint64_t{cycle};
            result.values += output;
        }
    }
    return result;
}

struct Scope {
    [[gnu::noinline]] PipelineTask compute(Result& result, uint32_t& output, uint32_t input, uint64_t cycle) {
        uint32_t value = 0;
        co_await PipelineRequest{cycle, "benchmark req1", [&] {
            value = respond(input) + 10u;
            result.req1_edges += value * cycle;
        }};
        co_await PipelineRequest{cycle + latency - 1, "benchmark req2", [&] {
            result.req2_edges += value * (cycle + latency - 1);
        }};
        output = value;
    }
};

Result coroutine(const std::vector<uint32_t>& inputs) {
    Result result;
    PipelineTaskQueue<Scope, uint32_t, latency> queue("benchmark");
    for (size_t cycle = 0; cycle < inputs.size() + latency - 1; ++cycle) {
        queue.execute(cycle < inputs.size(), [&](Scope& scope, uint32_t& output, uint64_t start) {
            return scope.compute(result, output, inputs[cycle], start);
        }, [&](const uint32_t* output) {
            if (output) result.values += *output;
        });
        queue.commit();
    }
    return result;
}

[[gnu::noinline]] PipelineTask oneSuspension(uint64_t& count) {
    co_await PipelineRequest{1, "benchmark suspension", [&] { ++count; }};
}

template<class Run>
double timePerInstance(size_t count, Run&& run) {
    const auto start = std::chrono::steady_clock::now();
    run();
    return std::chrono::duration<double, std::nano>(std::chrono::steady_clock::now() - start).count() / count;
}

} // namespace

int main() {
    const size_t count = 1'000'000;
    std::vector<uint32_t> inputs(count);
    uint32_t state = 31;
    for (auto& input : inputs) {
        state = state * 1664525u + 1013904223u;
        input = state;
    }
    Result direct, explicit_state, generated;
    const double plain_ns = timePerInstance(count, [&] { direct = ordinary(inputs); });
    const double manual_ns = timePerInstance(count, [&] { explicit_state = manual(inputs); });
    const double coroutine_ns = timePerInstance(count, [&] { generated = coroutine(inputs); });
    if (direct.values != generated.values || explicit_state != generated) return 1;
    std::printf("ns/instance ordinary=%.2f manual=%.2f coroutine=%.2f\n", plain_ns, manual_ns, coroutine_ns);

    const std::vector<uint32_t> sample(inputs.begin(), inputs.begin() + 256);
    FrameStats frames;
    tracking = &frames;
    generated = coroutine(sample);
    tracking = nullptr;
    if (frames.live != 0 || frames.count != sample.size() || generated != manual(sample)) return 1;
    std::printf("frame_bytes=%zu peak_frames=%zu peak_frame_bytes=%zu\n",
                frames.bytes / frames.count, frames.peak, frames.peak * (frames.bytes / frames.count));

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
