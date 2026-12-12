#include "detail.hpp"
#include "cppparse.hpp"
#include "debugmap.hpp"

#include <sstream>

vector<VulTempPipelineRequest> vulmodule::detail::parsePipelineRequests(
    const vector<string>& lines, const VulDebugLocs& debug) {
    auto markers = cppparse::findStatementMacros(lines, "AT_STAGE");
    for (const string& name : {"AFTER_CYCLES", "SAMPLE_AT"}) {
        auto extra = cppparse::findStatementMacros(lines, name);
        markers.insert(markers.end(), std::make_move_iterator(extra.begin()), std::make_move_iterator(extra.end()));
    }
    std::sort(markers.begin(), markers.end(), [](const auto& left, const auto& right) {
        const auto& a = left.entry.pos;
        const auto& b = right.entry.pos;
        return std::tie(a.line, a.column) < std::tie(b.line, b.column);
    });
    auto sourceLocation = [&](const cppparse::LinePosition& pos) {
        auto loc = debug.at(pos.line);
        loc.column += pos.column;
        return loc;
    };
    vector<VulTempPipelineRequest> requests;
    for (const auto& marker : markers) {
        const auto& annotation = marker.entry.name;
        const auto loc = sourceLocation(marker.entry.pos);
        VulErrorContextGuard guard(annotation + " at " + loc.file + ":" + std::to_string(loc.line) + ":" +
                                   std::to_string(loc.column));
        const auto& args = marker.entry.args;
        if (annotation == "SAMPLE_AT") {
            if (args.size() != 3 || !isValidIdentifier(args[1]) || args[2].empty())
                throw VulException("SAMPLE_AT expects a stage, a local REGISTER name and a writable target");
            const auto source = marker.entry.arg_pos[1];
            VulTempPipelineRequest sample;
            sample.sample = true;
            sample.port = args[1];
            sample.acceptance_target = args[2];
            sample.location = sourceLocation(source);
            sample.begin = {marker.entry.pos.line, marker.entry.pos.column};
            sample.callee = {source.line, source.column};
            sample.end = {marker.end.line, marker.end.column};
            sample.stage_expression = args[0];
            requests.push_back(std::move(sample));
            continue;
        }
        if (args.size() != 3 && args.size() != 4)
            throw VulException(annotation + " expects a cycle constraint, a reserve ratio, a REQUEST call and an optional acceptance target");
        const auto& callee = marker.entry.arg_pos[2];
        const auto call = cppparse::parseMacroFragment(args[2], callee);
        if (call.has_body) throw VulException(annotation + " expects a direct REQUEST call");
        if (call.name == "AT_STAGE" || call.name == "AFTER_CYCLES")
            throw VulException(annotation + " annotation cannot be nested");
        VulTempPipelineRequest request;
        request.port = call.name;
        request.arguments = call.args;
        if (args.size() == 4) {
            request.acceptance_target = args[3];
            if (request.acceptance_target.empty())
                throw VulException(annotation + " acceptance target must be a writable expression");
        }
        request.location = sourceLocation(callee);
        request.begin = {marker.entry.pos.line, marker.entry.pos.column};
        request.callee = {callee.line, callee.column};
        request.end = {marker.end.line, marker.end.column};
        request.stage_expression = args[0];
        request.reserve_literal = args[1];
        request.relative = annotation == "AFTER_CYCLES";
        requests.push_back(std::move(request));
    }
    return requests;
}

string describePipelineRequest(const VulStaticPipeline& pipe, const VulStaticPipelineRequest& request) {
    const auto& loc = request.location;
    return "PIPELINE '" + pipe.name + (request.sample ? "' SAMPLE_AT '" : "' REQUEST '") + request.port + "' stage " +
        std::to_string(request.stage) + " at " + loc.file + ":" + std::to_string(loc.line) + ":" +
        std::to_string(loc.column);
}

string pipelineSamplePort(const VulStaticPipelineRequest& sample) {
    return "__vul_pipeline_sample_" + sample.port + "_s" + std::to_string(sample.stage);
}

bool mutuallyExclusivePipelineRequests(const VulStaticPipelineRequest& first,
                                       const VulStaticPipelineRequest& second) {
    return std::any_of(first.branches.begin(), first.branches.end(), [&](auto branch) {
        return std::find(second.branches.begin(), second.branches.end(), -branch) != second.branches.end();
    });
}

string vulmodule::detail::pipelineRequestCode(const VulStaticPipeline& pipe, vector<size_t>& line_starts) {
    string text;
    for (const auto& line : pipe.codelines) {
        line_starts.push_back(text.size());
        text += line + "\n";
    }
    return text;
}

vector<string> rewritePipelineRequests(const VulStaticPipeline& pipe,
    const std::function<string(const VulStaticPipelineRequest&)>& replace, bool coroutine) {
    vector<size_t> starts;
    string text = vulmodule::detail::pipelineRequestCode(pipe, starts);
    auto early_return = coroutine ? pipe.early_returns.rbegin() : pipe.early_returns.rend();
    auto rewrite_returns_after = [&](size_t offset) {
        while (early_return != pipe.early_returns.rend()) {
            const auto position = starts.at(early_return->first) + early_return->second;
            if (position < offset) break;
            text.insert(position, "co_");
            ++early_return;
        }
    };
    for (auto it = pipe.requests.rbegin(); it != pipe.requests.rend(); ++it) {
        const auto& request = *it;
        const auto start = starts.at(request.begin.first) + request.begin.second;
        const auto end = starts.at(request.end.first) + request.end.second + 1;
        rewrite_returns_after(end);
        string replacement = replace(request);
        if (!request.acceptance_target.empty())
            replacement = "(" + request.acceptance_target + ") = " + replacement;
        const size_t old_lines = request.end.first - request.begin.first;
        const size_t new_lines = std::count(replacement.begin(), replacement.end(), '\n');
        if (old_lines > new_lines) replacement.append(old_lines - new_lines, '\n');
        text.replace(start, end - start, replacement);
    }
    rewrite_returns_after(0);
    vector<string> lines;
    std::istringstream body(text);
    for (string line; std::getline(body, line);) lines.push_back(line + "\n");
    return lines;
}

// Timing analysis needs the expanded control flow. Emit each specialized body in
// its own function afterwards so free names cannot capture a caller's locals.
void emitPipelineSubtasks(const VulStaticPipeline& pipe, vector<string>& body,
                          vector<string>& definitions, VulDebugLocs& debug, const string& owner_type) {
    const bool simulation = !owner_type.empty();
    const bool coroutine = simulation && (!pipe.requests.empty() || pipe.flow);
    for (auto line : pipe.subtask_returns) {
        auto& code = body.at(line);
        code.replace(0, code.find(" = ") + 3, coroutine ? "co_return " : "return ");
    }
    // Children precede parents. Keep argument temporaries in the caller, including
    // any lifetime-extended objects passed by reference to a suspended child.
    for (const auto& task : pipe.subtasks) {
        string signature = coroutine ? "vulstorage::PipelineSubtask<" + task.type + ">" : task.type;
        if (!simulation) signature = "static " + signature;
        signature += " " + task.name + "(";
        string call = task.value.empty() ? "" : task.value + " = ";
        if (coroutine) call += "co_await ";
        call += task.name + "(";
        if (coroutine) {
            signature += owner_type + "* __vul_owner, uint64_t __vul_start";
            call += "__vul_owner, __vul_start";
        }
        for (size_t i = 0; i < task.parameters.size(); ++i) {
            if (coroutine || i) { signature += ", "; call += ", "; }
            signature += task.parameters[i];
            call += task.arguments[i];
        }
        const auto& loc = pipe.codelines_debug.at(task.closing_line);
        vulDebugAppendLine(definitions, debug, signature + ") {\n", loc);
        for (size_t i = task.body_line; i < task.closing_line; ++i) {
            vulDebugAppendLine(definitions, debug, body.at(i), pipe.codelines_debug.at(i));
            body[i] = "\n";
        }
        if (coroutine && task.value.empty()) vulDebugAppendLine(definitions, debug, "co_return;\n", loc);
        vulDebugAppendLine(definitions, debug, "}\n", loc);
        body.at(task.closing_line) = call + "); }\n";
    }
}
