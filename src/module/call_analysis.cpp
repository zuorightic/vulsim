// Copyright (c) 2025 Meng Chengzhen, in Shandong University
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//     http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.

#include "detail.hpp"
#include "cppparse.hpp"
#include <cctype>
#include <regex>
#include <set>

void detectRequestCallInLogicBlocks(VulStaticModuleInstance &module_instance) {
    vector<std::pair<string, LogicBlockCall>> valid_function_names;
    for (const auto &req_entry : module_instance.requests) {
        LogicBlockCall call;
        call.instance = "";
        call.port = req_entry.first;
        valid_function_names.push_back({req_entry.first, call});
    }
    for (const auto &use : module_instance.child_service_uses) {
        LogicBlockCall call;
        call.instance = use.instance_name;
        call.port = use.service_name;
        valid_function_names.push_back({use.alias_name, call});
    }
    for (auto &serv_entry: module_instance.serv_logic_blocks) {
        auto &serv_lb = serv_entry.second;
        for (auto &func_entry : valid_function_names) {
            if (cppparse::codeblockContainsFunctionCall(serv_lb.codelines, func_entry.first)) {
                serv_lb.call_requests.push_back(func_entry.second);
            }
        }
    }
    for (auto &tb: module_instance.tick_blocks) {
        for (auto &func_entry : valid_function_names) {
            if (cppparse::codeblockContainsFunctionCall(tb.codelines, func_entry.first)) {
                tb.call_requests.push_back(func_entry.second);
            }
        }
    }
    for (auto& pipe : module_instance.pipelines) {
        vector<size_t> line_starts;
        const auto source = vulmodule::detail::pipelineRequestCode(pipe, line_starts);
        if (pipe.requests.empty() && !pipe.flow && std::none_of(valid_function_names.begin(), valid_function_names.end(),
                [&](const auto& entry) {
                    return !vulmodule::detail::transactionCallIndices(source, entry.first, true).empty();
                })) continue;
        auto text = vulmodule::detail::resolveConstexprCode(
            source, module_instance.connection_config);
        const size_t annotated_sites = pipe.requests.size();
        vulmodule::detail::classifyPipelineRequests(pipe, source, text, line_starts);
        if (pipe.requests.size() < annotated_sites) {
            line_starts.clear();
            text = vulmodule::detail::resolveConstexprCode(
                vulmodule::detail::pipelineRequestCode(pipe, line_starts), module_instance.connection_config);
        }
        for (const auto& entry : valid_function_names) {
            const auto& name = entry.first;
            for (const auto& [offset, index] : vulmodule::detail::transactionCallIndices(text, name, true)) {
                const bool annotated = index.empty() && std::any_of(pipe.requests.begin(), pipe.requests.end(),
                    [&](const auto& site) {
                        return !site.sample && site.port == name &&
                            offset == line_starts.at(site.callee.first) + site.callee.second;
                    });
                if (annotated) continue;
                const auto line = std::upper_bound(line_starts.begin(), line_starts.end(), offset) - line_starts.begin() - 1;
                const auto& origin = pipe.codelines_debug.at(line);
                const auto location = origin.file + ":" + std::to_string(origin.line) + ":" +
                                      std::to_string(origin.column + offset - line_starts[line]);
                throw VulException("Transaction call '" + name + "' in PIPELINE '" + pipe.name +
                                   "' requires a fixed-stage REQUEST annotation at " + location);
            }
        }
    }
}

namespace vulmodule::detail {

namespace {
bool isIdentChar(char c) {
    return std::isalnum(static_cast<unsigned char>(c)) || c == '_';
}

} // namespace

string joinCode(const vector<string> &lines) {
    string out;
    const auto stripped = cppparse::stripComments(lines);
    uint32_t line_number = 1;
    for (size_t i = 0; i < stripped.lines.size(); ++i) {
        while (line_number < stripped.mapping[i]) { out += "\n"; ++line_number; }
        out += stripped.lines[i] + "\n"; ++line_number;
    }
    return out;
}
size_t balancedEnd(const string &text, size_t start, char open, char close) {
    int depth = 0;
    bool quoted = false; char quote = 0;
    for (size_t i = start; i < text.size(); ++i) {
        if (quoted) { if (text[i] == '\\') ++i; else if (text[i] == quote) quoted = false; continue; }
        if (text[i] == '"' || text[i] == '\'') { quoted = true; quote = text[i]; continue; }
        if (text[i] == open) ++depth;
        if (text[i] == close && --depth == 0) return i;
    }
    throw VulException("Unbalanced constexpr conditional in transaction analysis");
}

vector<std::pair<size_t, string>> transactionCallIndices(string text, const string &name, bool unqualified_only) {
    text = cppparse::maskCppLiterals(std::move(text));
    vector<std::pair<size_t, string>> out;
    const std::regex identifier("\\b" + name + "\\b");
    for (std::sregex_iterator it(text.begin(), text.end(), identifier), end; it != end; ++it) {
        const size_t offset = it->position();
        const auto prefix = unqualified_only && offset > 0
            ? text.find_last_not_of(" \t\r\n", offset - 1) : string::npos;
        if (prefix != string::npos && (text[prefix] == '.' ||
            (prefix > 0 && (text.compare(prefix - 1, 2, "->") == 0 ||
                            text.compare(prefix - 1, 2, "::") == 0)))) continue;
        size_t position = it->position() + it->length();
        position = text.find_first_not_of(" \t\r\n", position);
        if (position == string::npos) continue;
        string expression;
        if (text[position] == '<') {
            const size_t begin = ++position;
            int parens = 0;
            for (; position < text.size(); ++position) {
                if (text[position] == '(') ++parens;
                else if (text[position] == ')') --parens;
                else if (text[position] == '>' && parens == 0) break;
            }
            if (position == text.size()) continue;
            expression = text.substr(begin, position - begin);
            if (expression.empty()) expression = " ";
            position = text.find_first_not_of(" \t\r\n", position + 1);
        }
        if (position < text.size() && text[position] == '(') out.push_back({it->position(), expression});
    }
    return out;
}

bool keywordAt(const string &text, size_t position, const string &keyword) {
    return text.compare(position, keyword.size(), keyword) == 0 &&
        (position + keyword.size() == text.size() || !isIdentChar(text[position + keyword.size()]));
}
size_t statementEnd(const string &text, size_t position) {
    position = text.find_first_not_of(" \t\r\n", position);
    if (position == string::npos) throw VulException("Missing constexpr statement body");
    if (text[position] == '{') return balancedEnd(text, position, '{', '}') + 1;
    if (keywordAt(text, position, "if")) {
        const size_t open = text.find('(', position + 2);
        if (open == string::npos) throw VulException("Invalid conditional statement");
        size_t end = statementEnd(text, balancedEnd(text, open, '(', ')') + 1);
        size_t next = text.find_first_not_of(" \t\r\n", end);
        if (next != string::npos && keywordAt(text, next, "else")) end = statementEnd(text, next + 4);
        return end;
    }
    if (keywordAt(text, position, "for") || keywordAt(text, position, "while") ||
        keywordAt(text, position, "switch")) {
        const size_t open = text.find('(', position);
        return statementEnd(text, balancedEnd(text, open, '(', ')') + 1);
    }
    if (keywordAt(text, position, "do"))
        return statementEnd(text, statementEnd(text, position + 2));
    for (size_t i = position; i < text.size(); ++i) {
        if (text[i] == '(') i = balancedEnd(text, i, '(', ')');
        else if (text[i] == '{') i = balancedEnd(text, i, '{', '}');
        else if (text[i] == '[') i = balancedEnd(text, i, '[', ']');
        else if (text[i] == ';') return i + 1;
    }
    throw VulException("Unterminated constexpr statement");
}

namespace {
struct ConditionalRange {
    size_t begin, then_end, end;
};

void findPipelineControl(const string& text, size_t position, size_t limit,
                         vector<size_t>& returns, vector<size_t>& timing_exits,
                         vector<size_t>& timed_statements, bool track_timing = true) {
    while (position < limit) {
        position = text.find_first_not_of(" \t\r\n", position);
        if (position >= limit) break;
        const size_t end = statementEnd(text, position);
        if (text[position] == '{') {
            findPipelineControl(text, position + 1, end - 1, returns, timing_exits, timed_statements, track_timing);
        } else if (keywordAt(text, position, "if")) {
            const size_t open = text.find('(', position + 2);
            const size_t body = balancedEnd(text, open, '(', ')') + 1;
            const size_t then_end = statementEnd(text, body);
            findPipelineControl(text, body, then_end, returns, timing_exits, timed_statements, track_timing);
            if (then_end < end) {
                const size_t other = text.find_first_not_of(" \t\r\n", then_end) + 4;
                findPipelineControl(text, other, end, returns, timing_exits, timed_statements, track_timing);
            }
        } else if (keywordAt(text, position, "for") || keywordAt(text, position, "while") ||
                   keywordAt(text, position, "switch")) {
            const size_t open = text.find('(', position);
            const size_t body = balancedEnd(text, open, '(', ')') + 1;
            findPipelineControl(text, body, end, returns, timing_exits, timed_statements, false);
        } else if (keywordAt(text, position, "do")) {
            const size_t body = position + 2;
            findPipelineControl(text, body, statementEnd(text, body), returns, timing_exits, timed_statements, false);
        } else if (keywordAt(text, position, "return")) {
            returns.push_back(position);
            if (track_timing) timing_exits.push_back(position);
        } else if (track_timing && (keywordAt(text, position, "AT_STAGE") ||
                                    keywordAt(text, position, "AFTER_CYCLES") ||
                                    keywordAt(text, position, "SAMPLE_AT"))) {
            timed_statements.push_back(position);
        }
        position = end;
    }
}

void discardPipelineRequest(VulStaticPipeline& pipe, const VulStaticPipelineRequest& request) {
    for (size_t line = request.begin.first; line <= request.end.first; ++line) {
        auto& code = pipe.codelines.at(line);
        const size_t begin = line == request.begin.first ? request.begin.second : 0;
        const size_t end = line == request.end.first ? request.end.second : code.size();
        std::fill(code.begin() + begin, code.begin() + end, ' ');
    }
}

void resolvePipelineStages(VulStaticPipeline& pipe, const vector<size_t>& positions,
                           const vector<ConditionalRange>& conditions, const vector<size_t>& exits,
                           bool direct_calls) {
    using Arrival = std::set<const VulStaticPipelineRequest*>;
    size_t next_request = 0;
    size_t next_condition = 0;
    size_t next_exit = 0;
    auto resolve = [&](auto&& visit, size_t limit, Arrival arrival) -> Arrival {
        while (true) {
            const auto request_pos = next_request < positions.size() ? positions[next_request] : string::npos;
            const auto exit_pos = next_exit < exits.size() ? exits[next_exit] : string::npos;
            const auto condition_pos = next_condition < conditions.size() ?
                conditions[next_condition].begin : string::npos;
            const auto position = std::min({request_pos, exit_pos, condition_pos});
            if (position >= limit) break;
            if (position == condition_pos) {
                const auto branch = conditions[next_condition++];
                auto then_arrival = visit(visit, branch.then_end, arrival);
                auto else_arrival = visit(visit, branch.end, std::move(arrival));
                then_arrival.merge(else_arrival);
                arrival = std::move(then_arrival);
                continue;
            }
            if (position == exit_pos) {
                ++next_exit;
                arrival.clear();
                continue;
            }
            auto& call = pipe.requests[next_request++];
            if (arrival.empty()) {
                call.stage = 0;
                continue;
            }
            auto stage = [](const auto* previous) { return previous ? previous->stage : 0; };
            if (call.relative_cycles) {
                const int first = stage(*arrival.begin());
                if (std::any_of(arrival.begin(), arrival.end(), [&](auto* previous) { return stage(previous) != first; }))
                    throw VulException("AFTER_CYCLES has a path-dependent arrival cycle at " + call.location.file +
                                       ":" + std::to_string(call.location.line) + " for REQUEST '" + call.port + "'");
                const auto target = int64_t{first} + *call.relative_cycles;
                if (target < 1 || target > pipe.latency)
                    throw VulException("AFTER_CYCLES resolves to stage " + std::to_string(target) +
                                       " outside PIPELINE latency 1.." + std::to_string(pipe.latency) + " at " +
                                       call.location.file + ":" + std::to_string(call.location.line));
                call.stage = static_cast<int>(target);
            }
            for (const auto* previous : arrival) {
                if (stage(previous) <= call.stage) continue;
                throw VulException("Fixed-stage request order moves backwards from " +
                                   describePipelineRequest(pipe, *previous) + " to " +
                                   describePipelineRequest(pipe, call));
            }
            // Before the first timed operation, the task is already executing in stage 1.
            call.same_cycle = direct_calls && std::all_of(arrival.begin(), arrival.end(),
                [&](const auto* previous) { return (previous ? previous->stage : 1) == call.stage; });
            arrival = {&call};
        }
        return arrival;
    };
    resolve(resolve, string::npos, {nullptr});
    std::erase_if(pipe.requests, [&](const auto& request) {
        if (request.stage != 0) return false;
        discardPipelineRequest(pipe, request);
        return true;
    });
}
} // namespace

void classifyPipelineRequests(VulStaticPipeline& pipe, const string& source, const string& text,
                              const vector<size_t>& line_starts) {
    // Remove statically discarded markers while keeping every surviving source coordinate.
    std::erase_if(pipe.requests, [&](const auto& request) {
        const auto position = line_starts.at(request.callee.first) + request.callee.second;
        if (text.compare(position, request.port.size(), request.port) == 0) return false;
        discardPipelineRequest(pipe, request);
        return true;
    });
    if (pipe.requests.empty() && !pipe.flow) return;
    vector<size_t> positions;
    positions.reserve(pipe.requests.size());
    for (const auto& request : pipe.requests) {
        const auto position = line_starts.at(request.callee.first) + request.callee.second;
        positions.push_back(position);
    }

    // Use the original control structure so removing an if constexpr does not change which if owns an else.
    const string searchable = cppparse::maskCppLiterals(source);
    const auto reachable = cppparse::maskCppLiterals(text);
    const std::regex unsupported_body(R"(\b(?:(for|while|switch)\s*\(|(do)\b))");
    for (std::sregex_iterator it(reachable.begin(), reachable.end(), unsupported_body), end; it != end; ++it) {
        const size_t after_keyword = it->position() + it->length();
        const size_t body = (*it)[2].matched ? after_keyword :
            balancedEnd(reachable, after_keyword - 1, '(', ')') + 1;
        if (std::none_of(positions.begin(), positions.end(), [&](auto position) { return position >= body; }))
            continue;
        const size_t end_body = statementEnd(reachable, body);
        for (size_t index = 0; index < positions.size(); ++index) {
            if (positions[index] < body || positions[index] >= end_body) continue;
            throw VulException("Fixed-stage REQUEST is unsupported inside '" +
                               (it->str(1) + it->str(2)) + "': " +
                               describePipelineRequest(pipe, pipe.requests[index]));
        }
    }
    const bool relative = std::any_of(pipe.requests.begin(), pipe.requests.end(),
        [](const auto& request) { return request.relative_cycles.has_value(); });
    const std::regex jump(R"(\bgoto\b)");
    const bool has_jump = std::regex_search(reachable, jump);
    const std::regex exception_control(R"(\b(?:try|catch)\b)");
    const bool structured = !has_jump && !std::regex_search(reachable, exception_control);
    vector<size_t> exits;
    vector<size_t> timed_statements;
    if ((structured && !positions.empty()) || std::regex_search(searchable, std::regex(R"(\breturn\b)"))) {
        vector<size_t> returns;
        findPipelineControl(searchable, 0, searchable.size(), returns, exits, timed_statements);
        for (auto position : returns) {
            const auto line = std::upper_bound(line_starts.begin(), line_starts.end(), position) - line_starts.begin() - 1;
            const size_t end = searchable.find_first_not_of(" \t\r\n", position + 6);
            if (end == string::npos || searchable[end] != ';') {
                const auto& location = pipe.codelines_debug.at(line);
                throw VulException("PIPELINE expects a void return at " + location.file + ":" +
                                   std::to_string(location.line));
            }
            pipe.early_returns.emplace_back(line, position - line_starts[line]);
        }
        std::erase_if(exits, [&](auto position) { return reachable.compare(position, 6, "return") != 0; });
    }
    const bool trace_control = relative || !exits.empty();
    vector<ConditionalRange> conditions;
    const bool direct_calls = structured && std::all_of(pipe.requests.begin(), pipe.requests.end(),
        [&](const auto& call) {
            const auto offset = line_starts.at(call.begin.first) + call.begin.second;
            return std::binary_search(timed_statements.begin(), timed_statements.end(), offset);
        });
    if (trace_control && has_jump)
        throw VulException("Relative requests and early returns require structured control flow in PIPELINE '" +
                           pipe.name + "'");
    if (!has_jump) {
        const std::regex conditional(R"(\bif\s*(?:constexpr\s*)?\()");
        for (std::sregex_iterator it(searchable.begin(), searchable.end(), conditional), end; it != end; ++it) {
            const auto start = static_cast<size_t>(it->position());
            const auto open = start + it->length() - 1;
            const auto then_start = balancedEnd(searchable, open, '(', ')') + 1;
            const auto then_end = statementEnd(searchable, then_start);
            const auto next = searchable.find_first_not_of(" \t\r\n", then_end);
            const bool has_else = next != string::npos && keywordAt(searchable, next, "else");
            const auto else_start = has_else ? next + 4 : then_end;
            const auto else_end = has_else ? statementEnd(searchable, else_start) : then_end;
            const auto inside = [&](auto position) { return position >= then_start && position < else_end; };
            if ((trace_control || direct_calls) && reachable.compare(start, 2, "if") == 0 &&
                (std::any_of(positions.begin(), positions.end(), inside) ||
                 std::any_of(exits.begin(), exits.end(), inside)))
                conditions.push_back({start, then_end, else_end});
            if (!has_else) continue;
            const auto branch = static_cast<int64_t>(start + 1);
            for (size_t index = 0; index < positions.size(); ++index) {
                const auto position = positions[index];
                if (position >= then_start && position < then_end)
                    pipe.requests[index].branches.push_back(branch);
                else if (position >= else_start && position < else_end)
                    pipe.requests[index].branches.push_back(-branch);
            }
        }
    }

    if (trace_control) {
        resolvePipelineStages(pipe, positions, conditions, exits, direct_calls);
        return;
    }
    for (size_t j = 1; j < pipe.requests.size(); ++j) {
        const auto& next = pipe.requests[j];
        for (size_t i = 0; i < j; ++i) {
            const auto& previous = pipe.requests[i];
            if (previous.stage <= next.stage || mutuallyExclusivePipelineRequests(previous, next)) continue;
            throw VulException("Fixed-stage request order moves backwards from " +
                               describePipelineRequest(pipe, previous) + " to " +
                               describePipelineRequest(pipe, next));
        }
    }
    if (direct_calls) resolvePipelineStages(pipe, positions, conditions, exits, true);
}

string resolveConstexprCode(string text, const VulStaticConfigLib &config, ConstexprForm form) {
    const std::regex pattern(R"(\bif\s+constexpr\s*\()");
    const string searchable = cppparse::maskCppLiterals(text);
    std::smatch match;
    size_t search = 0;
    while (search < text.size()) {
        const string tail = searchable.substr(search);
        if (!std::regex_search(tail, match, pattern)) break;
        const size_t begin = search + match.position();
        const size_t paren = begin + match.length() - 1;
        const size_t endparen = balancedEnd(text, paren, '(', ')');
        const size_t body = text.find_first_not_of(" \t\r\n", endparen + 1);
        const size_t body_end = statementEnd(text, body);
        size_t end = body_end;
        size_t other = end;
        size_t next = text.find_first_not_of(" \t\r\n", end);
        if (next != string::npos && keywordAt(text, next, "else")) {
            other = text.find_first_not_of(" \t\r\n", next + 4);
            end = statementEnd(text, other);
        }
        const bool enabled = calculateConstexprValue(text.substr(paren + 1, endparen - paren - 1), config) != 0;
        size_t selected = enabled ? body : other;
        size_t selected_end = enabled ? body_end : end;
        if (selected < selected_end && text[selected] == '{') { ++selected; --selected_end; }
        string chosen = resolveConstexprCode(text.substr(selected, selected_end - selected), config, form);
        if (form == ConstexprForm::FoldedConditions) {
            // Emit valid C++ with the original scopes, dangling-else binding and source coordinates.
            const auto literal = text.find_first_not_of(" \t\r\n", paren + 1);
            for (size_t i = paren + 1; i < endparen; ++i) if (text[i] != '\n') text[i] = ' ';
            text[literal] = enabled ? '1' : '0';
        } else {
            for (size_t i = begin; i < end; ++i) if (text[i] != '\n') text[i] = ' ';
        }
        text.replace(selected, chosen.size(), chosen);
        search = end;
    }
    return text;
}

} // namespace vulmodule::detail
