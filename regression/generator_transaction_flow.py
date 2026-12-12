#!/usr/bin/env python3
"""Verify dynamic flow, nested tasks, scheduled reads and parallel Execute."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]

WORKER = """\
SERVICE(push, ARG(uint32_t) value, ARG(bool) valid);
QUERY(result, Result);
REGISTER(status, uint32_t);

PIPELINE(sample, 3, IREG(input_value, uint32_t), IVALID(input_valid),
         OREG(output_value, uint32_t), OVALID(output_valid)) {
    uint32_t early = 0;
    uint32_t late = 0;
    uint32_t confirmed = 0;
    SAMPLE_AT(1, status, early);
    if ((input_value & 1u) != 0u) {
        SAMPLE_AT(3, status, late);
    }
    SAMPLE_AT(3, status, late);
    SAMPLE_AT(3, status, confirmed);
    output_value = input_value * 5u + early * 7u + (late | confirmed);
}

SERVICE(push, ARG(uint32_t) value, ARG(bool) valid) {
    status.setnext(value);
    input_value.setnext(value);
    input_valid.setnext(valid);
}

QUERY(result, Result) {
    return Result{output_valid.get(), output_value.get()};
}
"""

TOP = """\
SERVICE(push, ARG(uint32_t) value, ARG(bool) valid);
QUERY(observe, Observation);
CHILD_INSTANCE(Worker, left);
CHILD_INSTANCE(Worker, right);
USE_CHILD_SERVICE(left, push, push_left, ARG(uint32_t) value, ARG(bool) valid);
USE_CHILD_SERVICE(right, push, push_right, ARG(uint32_t) value, ARG(bool) valid);
USE_CHILD_QUERY(left, result, left_result, Result);
USE_CHILD_QUERY(right, result, right_result, Result);
SERVICE(push, ARG(uint32_t) value, ARG(bool) valid) {
    push_left(value, valid);
    push_right(value ^ 55u, valid);
}
QUERY(observe, Observation) { return Observation{left_result(), right_result()}; }
"""

MAIN = """\
#include <cstdio>
#include <cstdlib>
#include <vector>
#include <run.hpp>
TOP("Top.vul");
PROJECT(".");
REQUEST(push, ARG(uint32_t) value, ARG(bool) valid);
QUERY(observe, Observation);

SIMULATION() {
    struct Input { uint32_t value; bool valid; };
    std::vector<Input> history;
    for (int edge = 0; edge < 40; ++edge) {
        if (edge == 13 || edge == 30) {
            sim_reset();
            history.clear();
            auto got = observe();
            if (got.left.valid || got.right.valid) std::abort();
        }
        const Input input{(11u * edge + 5u) ^ (unsigned(edge) << 3), edge % 5 != 1};
        push(input.value, input.valid);
        history.push_back(input);
        sim_nextcycle();
        const bool valid = history.size() >= 4 && history[history.size() - 4].valid;
        const auto got = observe();
        if (got.left.valid != valid || got.right.valid != valid) std::abort();
        const auto check = [&](const Result& result, uint32_t mask) {
            if (!valid) return;
            const uint32_t launch = history[history.size() - 4].value ^ mask;
            const uint32_t late = history[history.size() - 2].value ^ mask;
            if (result.value != launch * 12u + late) std::abort();
        };
        check(got.left, 0);
        check(got.right, 55);
        std::printf("TRACE %d %d %u %u\\n", edge, valid,
                    valid ? got.left.value : 0, valid ? got.right.value : 0);
    }
}
"""

FLOW_PIPE = """\
SERVICE(offer_a, ARG(uint32_t) value, ARG(bool) valid);
SERVICE(offer_b, ARG(uint32_t) value);
SERVICE(control, ARG(bool) stalled, ARG(bool) canceled);
QUERY(result, FlowState);
REQUEST(begin_job, ARG(uint32_t) value, RESP(uint32_t) response);
REQUEST(finish_job, ARG(uint32_t) value);
REGISTER(stall_pipe, bool);
REGISTER(cancel_pipe, bool);

HELPER() {
    uint32_t finish_value(uint32_t value) {
        AFTER_CYCLES(
            3, 0.0,
            finish_job(value + 7u));
        return value + 7u;
    }
    void process(uint32_t value, uint32_t& target) {
        AT_STAGE(1, 0.0, begin_job(value, target));
        target = finish_value(target);
        return;
    }
}

PIPELINE(flow, 5, IREG(input, uint32_t, ports=2), IVALID(input_valid, ports=2),
         OREG(output, uint32_t), OVALID(output_valid),
         FLOW(ready_for_input, 2, 2, stall_pipe, cancel_pipe)) {
    uint32_t value = 0;
    process(input, value);
    output = value;
}

PIPELINE(early_exit, 1, IREG(other_input, uint32_t), IVALID(other_iv),
         OREG(other_output, uint32_t), OVALID(other_ov),
         FLOW(other_ready, 1, 1, false, false)) {
    other_output = other_input;
    if (other_input % 2u != 0u) return;
    other_output += 1u;
}

SERVICE(offer_a, ARG(uint32_t) value, ARG(bool) valid) {
    input.setnext<0>(value);
    input_valid.setnext<0>(valid);
    other_input.setnext(value);
    other_iv.setnext(valid);
}
SERVICE(offer_b, ARG(uint32_t) value) {
    input.setnext<1>(value);
    input_valid.setnext<1>(true);
}
SERVICE(control, ARG(bool) stalled, ARG(bool) canceled) {
    stall_pipe.setnext(stalled);
    cancel_pipe.setnext(canceled);
}
QUERY(result, FlowState) {
    return FlowState{ready_for_input(), output_valid.get(), output.get(),
                     other_ov.get(), other_output.get()};
}
"""

FLOW_TOP = """\
CHILD_INSTANCE(Pipe, pipe);
USE_CHILD_SERVICE(pipe, offer_a, offer_a, ARG(uint32_t) value, ARG(bool) valid);
USE_CHILD_SERVICE(pipe, offer_b, offer_b, ARG(uint32_t) value);
USE_CHILD_SERVICE(pipe, control, control, ARG(bool) stalled, ARG(bool) canceled);
USE_CHILD_QUERY(pipe, result, flow_result, FlowState);
CONNECT_CR_S(pipe, begin_job, begin_job);
CONNECT_CR_S(pipe, finish_job, finish_job);
REGISTER(begun, uint32_t);
REGISTER(finished, uint32_t);
REGISTER(begin_count, uint32_t);
REGISTER(finish_count, uint32_t);

SERVICE(drive, ARG(uint32_t) a, ARG(uint32_t) b, ARG(bool) clear, ARG(bool) stall, ARG(bool) cancel) {
    if (b) offer_b(b);
    if (a || clear) offer_a(a, a != 0);
    control(stall, cancel);
}
SERVICE(begin_job, ARG(uint32_t) value, RESP(uint32_t) response) {
    begun.setnext(value);
    begin_count.setnext(begin_count.get() + 1u);
    response = value * 3u;
}
SERVICE(finish_job, ARG(uint32_t) value) {
    finished.setnext(value);
    finish_count.setnext(finish_count.get() + 1u);
}
QUERY(observe, FlowObservation) {
    return FlowObservation{flow_result(), begun.get(), finished.get(), begin_count.get(), finish_count.get()};
}
"""

FLOW_MAIN = """\
#include <cstdio>
#include <cstdlib>
#include <deque>
#include <run.hpp>
TOP("Top.vul");
PROJECT(".");
REQUEST(drive, ARG(uint32_t) a, ARG(uint32_t) b, ARG(bool) clear, ARG(bool) stall, ARG(bool) cancel);
QUERY(observe, FlowObservation);

SIMULATION() {
    struct Job { uint32_t tag; unsigned issue; };
    std::deque<Job> jobs;
    FlowObservation expected{};
    unsigned beat = 0, edge = 0, next_issue = 0;
    uint32_t input = 0, other = 0;
    bool stall = false, cancel = false;
    unsigned blocked_by_ii = 0, blocked_by_capacity = 0, killed = 0;
    bool saw_priority_winner = false, saw_held_offer = false, saw_cancel_after_side_effect = false;

    const auto ready = [&] {
        return !stall && !cancel && beat >= next_issue && jobs.size() < 2;
    };
    const auto check = [&] {
        const auto got = observe();
        if (got.flow.ready != ready() || got.flow.valid != expected.flow.valid ||
            got.flow.output != expected.flow.output || got.begun != expected.begun ||
            got.finished != expected.finished || got.begin_count != expected.begin_count ||
            got.finish_count != expected.finish_count || got.flow.other_valid != expected.flow.other_valid ||
            got.flow.other_output != expected.flow.other_output) {
            std::fprintf(stderr, "Flow mismatch at edge %u (advancing beat %u)\\n", edge, beat);
            std::abort();
        }
        return got;
    };
    const auto step = [&](uint32_t a, uint32_t b, bool clear, bool next_stall, bool next_cancel) {
        drive(a, b, clear, next_stall, next_cancel);
        const auto before = check(); // Execute still sees the old committed offer and controls.
        const uint32_t offer = input;
        const bool paused = stall, flushed = cancel;
        expected.flow.valid = false;
        if (cancel) {
            killed += jobs.size();
            saw_cancel_after_side_effect |= !jobs.empty() && beat - jobs.front().issue == 4;
            jobs.clear();
            beat = next_issue = 0;
        } else if (!stall) {
            blocked_by_ii += input && beat < next_issue;
            blocked_by_capacity += input && jobs.size() == 2 && beat >= next_issue;
            if (input && ready()) {
                saw_priority_winner |= input == 11u;
                saw_held_offer |= input == 77u;
                jobs.push_back({input, beat});
                next_issue = beat + 2;
                expected.begun = input;
                ++expected.begin_count;
            }
            if (!jobs.empty() && beat == jobs.front().issue + 3) {
                expected.finished = jobs.front().tag * 3u + 7u;
                ++expected.finish_count;
            }
            if (!jobs.empty() && beat == jobs.front().issue + 4) {
                expected.flow.valid = true;
                expected.flow.output = jobs.front().tag * 3u + 7u;
                jobs.pop_front();
            }
            ++beat;
        }
        expected.flow.other_valid = other != 0;
        if (other) expected.flow.other_output = other | 1u;
        if (a || clear) {
            input = other = a;
        } else if (b) {
            input = b;
        }
        stall = next_stall;
        cancel = next_cancel;
        ++edge;
        sim_nextcycle();
        const auto after = check();
        std::printf("FLOW_TRACE %u,%u,%d,%d,%d,%d,%u,%d,%u,%d,%u\\n", edge, offer, paused, flushed,
                    before.flow.ready, before.begin_count != after.begin_count, after.begun,
                    before.finish_count != after.finish_count, after.finished,
                    after.flow.valid, after.flow.output);
    };

    sim_reset();
    check();
    step(11, 99, false, false, false); // Both write ports offer, port 0 wins.
    step(22, 0, false, false, false);  // Admit 11.
    step(33, 0, false, false, false);  // Block and withdraw 22 during II.
    step(44, 0, false, false, false);  // Admit 33, reaching capacity.
    step(77, 0, false, true, false);  // Finish 11 with no free admission slot.
    step(0, 0, false, true, false);    // Hold 77 over two stalls.
    step(0, 0, false, false, false);
    step(0, 0, false, false, false);   // Publish 11 and free a slot.
    step(0, 0, true, true, true);      // Admit 77 and finish 33. Set stall and cancel together.
    step(0, 0, false, true, false);   // Cancel both, preserving finished 33's side effect.
    step(55, 0, false, false, false);
    step(0, 0, true, false, false);   // Admit 55 after cancellation and stall.
    for (int i = 0; i < 6; ++i) step(0, 0, false, false, false);
    step(0, 66, false, false, false);  // Port 1 can win alone.
    step(0, 0, true, false, false);
    sim_reset(); // Destroy a void subtask suspended on a nested value-returning subtask.
    expected = {};
    jobs.clear();
    beat = next_issue = 0;
    check();
    step(88, 0, false, false, false);
    step(0, 0, false, false, false);   // Keep the committed offer through the next ready beat.
    step(0, 0, false, false, false);
    step(0, 0, true, false, false);    // Admit the held 88 a second time, then withdraw it.
    for (int i = 0; i < 6; ++i) step(0, 0, false, false, false);
    if (!blocked_by_ii || !blocked_by_capacity || killed != 2 || !saw_priority_winner ||
        !saw_held_offer || !saw_cancel_after_side_effect || expected.flow.output != 271u ||
        expected.begin_count != 2 || expected.finish_count != 2) {
        std::fprintf(stderr, "Flow coverage: II=%u capacity=%u killed=%u winner=%d "
                     "held=%d side_effect=%d output=%u\\n", blocked_by_ii, blocked_by_capacity,
                     killed, saw_priority_winner, saw_held_offer, saw_cancel_after_side_effect,
                     expected.flow.output);
        std::abort();
    }
    std::puts("FLOW PASS");
}
"""


def run(command, *, env=None, error=None):
    result = subprocess.run(command, cwd=ROOT, env=env, text=True, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, timeout=180)
    if error:
        assert result.returncode and error in result.stdout, result.stdout
    else:
        assert result.returncode == 0, result.stdout
    return result.stdout


def trace(log):
    return [line for line in log.splitlines() if line.startswith("TRACE ")]


def pooled_simulation(output):
    executable = output / "Main-pooled"
    run(["g++", "-std=c++20", "-O2", "-pthread", "-DVUL_PIPELINE_FRAME_POOL", "-I", output,
         output / "main.cpp", "-o", executable])
    return executable


with tempfile.TemporaryDirectory(prefix="vul-pipeline-flow-") as tmp:
    base = Path(tmp)
    case = base / "case"
    case.mkdir()
    (case / "header.uh").write_text(
        "STRUCT(FlowState) { bool ready; bool valid; uint32_t output; bool other_valid; uint32_t other_output; };\n"
        "STRUCT(FlowObservation) { FlowState flow; uint32_t begun; uint32_t finished; "
        "uint32_t begin_count; uint32_t finish_count; };\n")
    (case / "Pipe.vul").write_text(FLOW_PIPE)
    (case / "Top.vul").write_text(FLOW_TOP)
    main = case / "Main.utb"
    main.write_text(FLOW_MAIN)
    output = base / "sim"
    run([ROOT / "build/vulsimgen", "-m", main, "-o", output])
    generated = "\n".join(path.read_text() for path in output.rglob("*.hpp"))
    assert "vulstorage::PipelineSubtask<void> __vul_pipeline_call_" in generated
    assert "vulstorage::PipelineSubtask<uint32_t> __vul_pipeline_call_" in generated
    assert "FLOW PASS" in run([output / "run.sh"])
    verbose = run([output / "Main"], env={**os.environ, "VUL_PIPELINE_TASK_TRACE": "1"})
    assert sum("pipe.flow cancel " in line for line in verbose.splitlines()) == 2, verbose
    pooled = run([pooled_simulation(output)], env={**os.environ, "VUL_PIPELINE_TASK_TRACE": "1"})
    assert pooled == verbose
    if os.environ.get("VUL_FLOW_TRACE_CSV"):
        rows = [line.removeprefix("FLOW_TRACE ") for line in verbose.splitlines() if line.startswith("FLOW_TRACE ")]
        Path(os.environ["VUL_FLOW_TRACE_CSV"]).write_text(
            "edge,offer,stall,cancel,ready,begin,begin_arg,finish,finish_arg,ov,output\n" + "\n".join(rows) + "\n")
    run([ROOT / "build/vulrtlgen", "-m", main, "-o", base / "rtl"],
        error="PIPELINE FLOW is available in vulsimgen")
    for replacement, diagnostic in [
        ("ready_for_input, 0, 2, stall_pipe, cancel_pipe", "requires positive II and capacity"),
        ("ready_for_input, 2, 6, stall_pipe, cancel_pipe", "requires positive II and capacity"),
        ("ready_for_input, 2, 2, input_valid, cancel_pipe", "ordinary scalar bool REGISTER"),
    ]:
        (case / "Pipe.vul").write_text(FLOW_PIPE.replace(
            "ready_for_input, 2, 2, stall_pipe, cancel_pipe", replacement))
        run([ROOT / "build/vulsimgen", "-m", main, "-o", base / "invalid"], error=diagnostic)
    print("PASS FLOW admission, priority, II, capacity, stalls, nested task cancellation and reset", flush=True)


with tempfile.TemporaryDirectory(prefix="vul-pipeline-37-") as tmp:
    base = Path(tmp)
    case = base / "case"
    case.mkdir()
    (case / "header.uh").write_text(
        "STRUCT(Result) { bool valid; uint32_t value; };\n"
        "STRUCT(Observation) { Result left; Result right; };\n")
    (case / "Worker.vul").write_text(WORKER)
    (case / "Top.vul").write_text(TOP)
    (case / "Main.utb").write_text(MAIN)
    backends = [("cpp", "vulsimgen", []), ("native", "vulrtlgen", [])]
    if os.environ.get("VUL_REGRESSION_CIRCT", "1") != "0":
        backends.append(("circt", "vulrtlgen", ["--circt"]))
    backends.append(("auto", "vulrtlgen", ["--auto-pipeline", "--target-backend", "asap7",
                                          "--target-period-ps", "1200", "--mul-block-widths", "0",
                                          "--add-limb-widths", "0"]))
    reference = None
    for name, tool, flags in backends:
        output = base / name
        run([ROOT / "build" / tool, "-m", case / "Main.utb", "-o", output, *flags])
        actual = trace(run([output / "run.sh"], env={**os.environ, "VUL_SIM_WORKERS": "1"}))
        assert len(actual) == 40
        if reference is None:
            reference = actual
        assert actual == reference
        if name == "cpp":
            main = output / "Main"
            generated = "\n".join(path.read_text() for path in output.rglob("*.hpp"))
            assert "vulstorage::parallelExecute(" in generated, "vulsimgen did not group independent siblings"
            assert "(early) = /* SAMPLE_AT(1) */ __vul_owner->status.get();" in generated
            assert generated.count("(late) = /* SAMPLE_AT(3) */ co_await") == 4
            assert "(confirmed) = /* SAMPLE_AT(3) */ __vul_owner->status.get();" in generated
            parallel_env = {key: value for key, value in {**os.environ, "VUL_SIM_WORKERS": "2"}.items()
                            if key != "VUL_PIPELINE_TASK_TRACE"}
            for _ in range(3):
                assert trace(run([main], env=parallel_env)) == reference
            assert trace(run([pooled_simulation(output)], env=parallel_env)) == reference
        if name == "auto":
            reports = list(output.rglob("*.pipeline_sample.cpp.autopipe/result.json"))
            assert len(reports) == 2, reports
            for path in reports:
                report = json.loads(path.read_text())
                assert [entry["stage"] for entry in report["samples"]] == [1, 3, 3, 3]
                assert list(sorted(report["fixed_port_stages"].values())) == [0, 2]
        print(f"PASS {name}: state reads use the commit visible at their own stages", flush=True)
    (case / "Worker.vul").write_text(WORKER.replace("SAMPLE_AT(3, status, late)",
                                                   "SAMPLE_AT(4, status, late)"))
    for tool in ("vulsimgen", "vulrtlgen"):
        run([ROOT / "build" / tool, "-m", case / "Main.utb", "-o", base / "invalid"],
            error="SAMPLE_AT stage must be between 1 and 3")
    print("PASS shared sampling diagnostics and three identical two-worker traces", flush=True)
