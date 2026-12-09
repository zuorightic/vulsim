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
        if (valid_function_names.empty()) continue;
        vector<size_t> line_starts;
        const auto source = vulmodule::detail::pipelineRequestCode(pipe, line_starts);
        if (pipe.requests.empty() && std::none_of(valid_function_names.begin(), valid_function_names.end(),
                [&](const auto& entry) {
                    return !vulmodule::detail::transactionCallIndices(source, entry.first, true).empty();
                })) continue;
        const auto text = vulmodule::detail::activeConstexprCode(
            source, module_instance.connection_config);
        vulmodule::detail::classifyPipelineRequests(pipe, source, text, line_starts);
        for (const auto& entry : valid_function_names) {
            const auto& name = entry.first;
            for (const auto& [offset, index] : vulmodule::detail::transactionCallIndices(text, name, true)) {
                const bool annotated = index.empty() && std::any_of(pipe.requests.begin(), pipe.requests.end(),
                    [&](const auto& site) {
                        return site.port == name && offset == line_starts.at(site.callee.first) + site.callee.second;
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
namespace {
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
} // namespace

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

namespace {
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
    if (keywordAt(text, position, "for") || keywordAt(text, position, "while")) {
        const size_t open = text.find('(', position);
        return statementEnd(text, balancedEnd(text, open, '(', ')') + 1);
    }
    for (size_t i = position; i < text.size(); ++i) {
        if (text[i] == '(') i = balancedEnd(text, i, '(', ')');
        else if (text[i] == '{') i = balancedEnd(text, i, '{', '}');
        else if (text[i] == '[') i = balancedEnd(text, i, '[', ']');
        else if (text[i] == ';') return i + 1;
    }
    throw VulException("Unterminated constexpr statement");
}
} // namespace

void classifyPipelineRequests(VulStaticPipeline& pipe, const string& source, const string& text,
                              const vector<size_t>& line_starts) {
    // Remove statically discarded markers while keeping every surviving source coordinate.
    std::erase_if(pipe.requests, [&](const auto& request) {
        const auto position = line_starts.at(request.callee.first) + request.callee.second;
        if (text.compare(position, request.port.size(), request.port) == 0) return false;
        for (size_t line = request.begin.first; line <= request.end.first; ++line) {
            auto& code = pipe.codelines.at(line);
            const size_t begin = line == request.begin.first ? request.begin.second : 0;
            const size_t end = line == request.end.first ? request.end.second : code.size();
            std::fill(code.begin() + begin, code.begin() + end, ' ');
        }
        return true;
    });
    if (pipe.requests.empty()) return;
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
    const std::regex repeated_control(R"(\b(for|while|do|goto|switch)\b)");
    if (!std::regex_search(searchable, repeated_control)) {
        const std::regex conditional(R"(\bif\s*(?:constexpr\s*)?\()");
        for (std::sregex_iterator it(searchable.begin(), searchable.end(), conditional), end; it != end; ++it) {
            const auto start = static_cast<size_t>(it->position());
            const auto open = start + it->length() - 1;
            const auto then_start = balancedEnd(searchable, open, '(', ')') + 1;
            const auto then_end = statementEnd(searchable, then_start);
            const auto next = searchable.find_first_not_of(" \t\r\n", then_end);
            if (next == string::npos || !keywordAt(searchable, next, "else")) continue;
            const auto else_end = statementEnd(searchable, next + 4);
            const auto branch = static_cast<int64_t>(start + 1);
            for (size_t index = 0; index < positions.size(); ++index) {
                const auto position = positions[index];
                if (position >= then_start && position < then_end)
                    pipe.requests[index].branches.push_back(branch);
                else if (position >= next + 4 && position < else_end)
                    pipe.requests[index].branches.push_back(-branch);
            }
        }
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
}

string activeConstexprCode(string text, const VulStaticConfigLib &config) {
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
        string chosen = activeConstexprCode(text.substr(selected, selected_end - selected), config);
        string replacement = text.substr(begin, end - begin);
        for (auto &c : replacement) if (c != '\n') c = ' ';
        replacement.replace(selected - begin, chosen.size(), chosen);
        text.replace(begin, end - begin, replacement);
        search = end;
    }
    return text;
}

} // namespace vulmodule::detail
