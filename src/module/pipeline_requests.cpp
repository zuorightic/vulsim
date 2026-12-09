#include "detail.hpp"

#include <sstream>

string describePipelineRequest(const VulStaticPipeline& pipe, const VulStaticPipelineRequest& request) {
    const auto& loc = request.location;
    return "PIPELINE '" + pipe.name + "' REQUEST '" + request.port + "' stage " +
        std::to_string(request.stage) + " at " + loc.file + ":" + std::to_string(loc.line) + ":" +
        std::to_string(loc.column);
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
    const std::function<string(const VulStaticPipelineRequest&)>& replace) {
    vector<size_t> starts;
    string text = vulmodule::detail::pipelineRequestCode(pipe, starts);
    for (auto it = pipe.requests.rbegin(); it != pipe.requests.rend(); ++it) {
        const auto& request = *it;
        const auto start = starts.at(request.begin.first) + request.begin.second;
        const auto end = starts.at(request.end.first) + request.end.second + 1;
        string replacement = replace(request);
        const size_t old_lines = request.end.first - request.begin.first;
        const size_t new_lines = std::count(replacement.begin(), replacement.end(), '\n');
        if (old_lines > new_lines) replacement.append(old_lines - new_lines, '\n');
        text.replace(start, end - start, replacement);
    }
    vector<string> lines;
    std::istringstream body(text);
    for (string line; std::getline(body, line);) lines.push_back(line + "\n");
    return lines;
}
