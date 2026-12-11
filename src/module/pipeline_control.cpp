#include "detail.hpp"
#include "cppparse.hpp"
#include "debugmap.hpp"
#include "stringop.hpp"

#include <limits>
#include <regex>
#include <string_view>

namespace vulmodule::detail {
namespace {

constexpr auto whitespace = " \t\r\n";

struct Source {
    string code;
    string masked;
    vector<size_t> starts;
    const VulDebugLocs& debug;

    Source(const vector<string>& lines, const VulDebugLocs& locations) : debug(locations) {
        for (const auto& line : lines) {
            starts.push_back(code.size());
            code += line + "\n";
        }
        masked = cppparse::maskCppLiterals(code);
    }

    VulDebugLoc location(size_t offset) const {
        const auto line = std::upper_bound(starts.begin(), starts.end(), offset) - starts.begin() - 1;
        auto loc = debug.at(line);
        loc.column += offset - starts[line];
        return loc;
    }
};

struct Output {
    vector<string> lines;
    VulDebugLocs debug;
    vector<VulPipelineSubtask> subtasks;
    vector<size_t> subtask_returns;

    void append(const string& text, const VulDebugLoc& loc) {
        size_t start = 0;
        while (true) {
            const auto newline = text.find('\n', start);
            vulDebugAppendLine(lines, debug, text.substr(start, newline - start), loc);
            if (newline == string::npos) break;
            start = newline + 1;
        }
    }

    void copy(const Source& source, size_t begin, size_t end, const VulStaticConfigLib* iteration = nullptr) {
        // Ordinary code can also test the unrolled index, even inside an untimed inner loop.
        auto fragment = std::string_view(source.code).substr(begin, end - begin);
        string folded;
        if (iteration && fragment.find("constexpr") != string::npos) {
            folded = resolveConstexprCode(string(fragment), *iteration, ConstexprForm::FoldedConditions);
            fragment = folded;
        }
        for (size_t offset = 0; offset < fragment.size();) {
            const auto newline = fragment.find('\n', offset);
            append(string(fragment.substr(offset, newline - offset)), source.location(begin + offset));
            if (newline == string::npos) break;
            offset = newline + 1;
        }
    }
};

bool hasAnnotation(const string& code) {
    static const std::regex annotation(R"(\b(?:AT_STAGE|AFTER_CYCLES|SAMPLE_AT)\s*\()");
    return std::regex_search(code, annotation);
}

std::pair<ConfigRealValue, ConfigRealValue> inductionRange(string type) {
    static const std::regex spaces(R"(\s+)");
    type = std::regex_replace(type, spaces, " ");
    static const std::map<string, int> native_widths{
        {"int", 32}, {"signed", 32}, {"signed int", 32}, {"unsigned", -32}, {"unsigned int", -32},
        {"short", 16}, {"short int", 16}, {"unsigned short", -16}, {"unsigned short int", -16},
        {"long", 64}, {"long int", 64}, {"unsigned long", -64}, {"unsigned long int", -64},
        {"long long", 64}, {"long long int", 64}, {"unsigned long long", -64}, {"unsigned long long int", -64},
    };
    int width;
    if (const auto found = native_widths.find(type); found != native_widths.end()) {
        width = found->second;
    } else {
        static const std::regex exact_width(R"((u?)int(8|16|32|64)(?:_t)?)");
        std::smatch match;
        if (!std::regex_match(type, match, exact_width))
            throw VulException("Timed for loop requires a built-in or fixed-width integer index");
        width = std::stoi(match[2].str());
        if (!match[1].str().empty()) width = -width;
    }
    const auto maximum = std::numeric_limits<ConfigRealValue>::max();
    if (width < 0) return {0, width == -64 ? maximum : (int64_t{1} << -width) - 1};
    if (width == 64) return {std::numeric_limits<ConfigRealValue>::min(), maximum};
    const auto minimum = -(int64_t{1} << (width - 1));
    return {minimum, -minimum - 1};
}

struct Helper {
    string name, type;
    vector<string> parameters;
    size_t start, body, end;
    bool timed;
};

vector<Helper> findHelpers(const Source& source) {
    vector<Helper> functions;
    const auto& text = source.masked;
    const std::regex signature(R"(([\s\S]+?)\b([A-Za-z_]\w*)\s*\([\s\S]*\)\s*)");
    for (size_t cursor = 0; cursor < text.size();) {
        const auto start = text.find_first_not_of(whitespace, cursor);
        if (start == string::npos) break;
        cursor = start;
        while (cursor < text.size() && text[cursor] != ';' && text[cursor] != '{') {
            if (text[cursor] == '(') cursor = balancedEnd(text, cursor, '(', ')');
            ++cursor;
        }
        if (cursor == text.size()) break;
        if (text[cursor] == ';') {
            ++cursor;
            continue;
        }
        const auto body = cursor + 1;
        cursor = balancedEnd(text, cursor, '{', '}') + 1;
        const string header = text.substr(start, body - start - 1);
        std::smatch match;
        if (!std::regex_match(header, match, signature)) {
            if (hasAnnotation(text.substr(body, cursor - body - 1)))
                throw VulException("A timed HELPER requires a named function definition and an explicit return type");
            continue;
        }
        const auto name = start + match.position(2);
        const auto declaration = cppparse::parseMacroFragment(source.code.substr(name, body - name - 1), {0, 0});
        string type = stringop::trim(match[1].str());
        static const std::regex specifiers(R"(^(?:(?:inline|static|constexpr)\s+)+)");
        type = std::regex_replace(type, specifiers, "");
        functions.push_back({declaration.name, type, declaration.args, start, body, cursor,
                             hasAnnotation(text.substr(body, cursor - body - 1))});
    }

    bool changed = true;
    while (changed) {
        changed = false;
        for (auto& caller : functions) {
            if (caller.timed) continue;
            const auto body = text.substr(caller.body, caller.end - caller.body - 1);
            for (const auto& callee : functions) {
                if (!callee.timed || transactionCallIndices(body, callee.name).empty()) continue;
                caller.timed = true;
                changed = true;
                break;
            }
        }
    }
    for (const auto& function : functions) {
        if (function.timed && std::count_if(functions.begin(), functions.end(), [&](const auto& other) {
                return other.name == function.name;
            }) != 1)
            throw VulException("Timed HELPER '" + function.name + "' requires a unique function name");
    }
    std::erase_if(functions, [](const auto& function) { return !function.timed; });
    return functions;
}

class Expansion {
public:
    Expansion(const Source& source, const vector<Helper>& functions, const VulStaticConfigLib& config)
        : helpers(source), functions(functions), module_config(config) {}

    bool hasTimedCall(const string& code) const {
        return std::any_of(functions.begin(), functions.end(), [&](const auto& helper) {
            return !transactionCallIndices(code, helper.name).empty();
        });
    }

    bool emit(const Source& source, size_t begin, size_t end, const VulStaticConfigLib& config,
              Output& result, const string* return_target = nullptr, bool terminal = false,
              bool unrolled = false) {
        const auto& text = source.masked;
        bool returns = false;
        for (size_t position = begin; position < end;) {
            position = text.find_first_not_of(whitespace, position);
            if (position >= end) break;
            const auto finish = statementEnd(text, position);
            const string statement = text.substr(position, finish - position);
            const auto location = source.location(position);
            const bool timed = hasAnnotation(statement) || hasTimedCall(statement);
            const bool final_statement = terminal && text.find_first_not_of(whitespace, finish) >= end;
            if (text[position] == '{' && (timed || return_target)) {
                result.append("{", location);
                returns = emit(source, position + 1, finish - 1, config, result, return_target, final_statement, unrolled);
                result.append("}", location);
            } else if (keywordAt(text, position, "if") && (timed || return_target)) {
                returns = emitConditional(source, position, finish, config, result, return_target, final_statement, unrolled);
            } else if (keywordAt(text, position, "for") && timed) {
                emitLoop(source, position, finish, config, result, return_target);
            } else if (hasTimedCall(statement) || (return_target && keywordAt(text, position, "return"))) {
                emitCallOrReturn(source, position, finish, result, return_target, final_statement);
                returns = return_target && keywordAt(text, position, "return");
            } else if (unrolled && (keywordAt(text, position, "AT_STAGE") ||
                                    keywordAt(text, position, "AFTER_CYCLES") ||
                                    keywordAt(text, position, "SAMPLE_AT"))) {
                emitAnnotation(source, position, finish, config, result);
            } else {
                result.copy(source, position, finish, unrolled ? &config : nullptr);
            }
            position = finish;
        }
        return returns;
    }

private:
    const Source& helpers;
    const vector<Helper>& functions;
    const VulStaticConfigLib& module_config;
    vector<string> stack;
    size_t serial = 0;

    static void emitAnnotation(const Source& source, size_t position, size_t end,
                               const VulStaticConfigLib& config, Output& result) {
        const auto open = source.masked.find('(', position);
        const auto close = balancedEnd(source.masked, open, '(', ')');
        const auto loc = source.location(position);
        const auto macro = cppparse::parseMacroFragment(source.code.substr(position, close - position + 1), {0, 0});
        if (macro.args.empty()) {
            result.copy(source, position, end);
            return;
        }
        const auto value = calculateConstexprValue(macro.args[0], config);
        result.append(source.code.substr(position, open - position + 1) + std::to_string(value), loc);
        const auto first = source.code.find(macro.args[0], open + 1);
        result.copy(source, first + macro.args[0].size(), end);
    }

    bool emitConditional(const Source& source, size_t position, size_t end, const VulStaticConfigLib& config,
                         Output& result, const string* target, bool final_statement, bool unrolled) {
        const auto open = source.masked.find('(', position);
        const auto close = balancedEnd(source.masked, open, '(', ')');
        const auto header = source.masked.substr(position, close - position + 1);
        if (hasTimedCall(header))
            throw VulException("Assign the result of a timed HELPER before using it in an if condition");
        const auto then_end = statementEnd(source.masked, close + 1);
        const auto location = source.location(position);
        const bool has_else = then_end < end;
        const auto otherwise = has_else ? source.masked.find_first_not_of(whitespace, then_end) + 4 : end;
        const auto qualifier = stringop::trim(header.substr(2, open - position - 2));
        if (qualifier == "constexpr") {
            const bool chosen = calculateConstexprValue(source.code.substr(open + 1, close - open - 1), config) != 0;
            result.append("{", location);
            const bool returns = emit(source, chosen ? close + 1 : otherwise, chosen ? then_end : end,
                                      config, result, target, final_statement, unrolled);
            result.append("}", location);
            return returns;
        }
        result.copy(source, position, close + 1);
        result.append("{", location);
        const bool then_returns = emit(source, close + 1, then_end, config, result, target,
                                       final_statement && (has_else || (target && target->empty())), unrolled);
        result.append("}", location);
        if (!has_else) return false;
        result.append("else {", location);
        const bool else_returns = emit(source, otherwise, end, config, result, target, final_statement, unrolled);
        result.append("}", location);
        return then_returns && else_returns;
    }

    void emitLoop(const Source& source, size_t position, size_t end, const VulStaticConfigLib& config,
                  Output& result, const string* target) {
        const auto open = source.masked.find('(', position);
        const auto close = balancedEnd(source.masked, open, '(', ')');
        const auto location = source.location(position);
        const string header = source.code.substr(open + 1, close - open - 1);
        const string body = source.masked.substr(close + 1, end - close - 1);
        static const std::regex counted(
            R"(\s*([A-Za-z_]\w*(?:\s+[A-Za-z_]\w*)*)\s+([A-Za-z_]\w*)\s*=\s*([^;]+);\s*\2\s*(<=?)\s*([^;]+);\s*(?:\+\+\s*\2|\2\s*\+\+)\s*)");
        static const std::regex jump(R"(\b(?:break|continue|goto)\b)");
        std::smatch match;
        if (!std::regex_match(header, match, counted) || std::regex_search(body, jump))
            throw VulException("Fixed-stage REQUEST is unsupported inside 'for' without a compile-time counted loop");
        const auto first = calculateConstexprValue(match[3].str(), config);
        const auto limit = calculateConstexprValue(match[5].str(), config);
        const bool inclusive = match[4].str() == "<=";
        const string type = match[1].str();
        const string index = match[2].str();
        const auto [min_index, max_index] = inductionRange(type);
        if (first < min_index || first > max_index || limit < min_index || limit > max_index ||
            (inclusive && limit == max_index))
            throw VulException("Timed for loop bounds and its final increment must fit the index type");
        auto iteration = config;
        size_t count = 0;
        result.append("{", location);
        for (auto value = first; value < limit || (inclusive && value == limit); ++value) {
            if (++count > 1024)
                throw VulException("Timed for loop exceeds the supported static iteration range");
            iteration[index] = value;
            result.append("{", location);
            result.append("constexpr " + type + " " + index + " = " + std::to_string(value) + ";", location);
            emit(source, close + 1, end, iteration, result, target, false, true);
            result.append("}", location);
        }
        result.append("}", location);
    }

    void emitCallOrReturn(const Source& source, size_t position, size_t end, Output& result,
                          const string* target, bool terminal) {
        const auto location = source.location(position);
        const bool returning = target && keywordAt(source.masked, position, "return");
        if (returning && !terminal)
            throw VulException("Timed HELPER requires return at the end of its control path");
        const string statement = source.code.substr(position, end - position);
        const Helper* callee = nullptr;
        size_t start = 0;
        for (const auto& helper : functions) {
            const auto calls = transactionCallIndices(statement, helper.name);
            if (calls.empty()) continue;
            if (callee || calls.size() != 1 || !calls.front().second.empty())
                throw VulException("Use one direct timed HELPER call per statement");
            callee = &helper;
            start = calls.front().first;
        }
        string prefix = returning ? *target + " = " : "";
        if (!callee) {
            const string value = stringop::trim(statement.substr(6, statement.size() - 7));
            if (target->empty() != value.empty())
                throw VulException("Timed HELPER return must match its declared return type");
            if (!value.empty()) {
                result.subtask_returns.push_back(result.lines.size());
                result.append(prefix + value + ";", location);
            }
            return;
        }
        const auto open = source.masked.find('(', position + start);
        const auto close = balancedEnd(source.masked, open, '(', ')');
        const string before = stringop::trim(source.code.substr(position, start));
        if ((!before.empty() && !before.ends_with('=') && !(returning && before == "return")) ||
            source.masked.find_first_not_of(whitespace, close + 1) != end - 1)
            throw VulException("A timed HELPER call must be a statement, the full right-hand side of an assignment, or the return value");
        if (!returning && !before.empty()) prefix = before + " ";
        const auto call = cppparse::parseMacroFragment(source.code.substr(position + start, close - position - start + 1), {0, 0});
        if (returning && target->empty())
            throw VulException("A void timed HELPER uses a bare return");
        if (!prefix.empty() && callee->type == "void")
            throw VulException("A void timed HELPER has no return value");
        if (call.args.size() != callee->parameters.size())
            throw VulException("Wrong number of arguments to timed HELPER '" + callee->name + "'");
        if (std::find(stack.begin(), stack.end(), callee->name) != stack.end())
            throw VulException("Recursive timed HELPER call to '" + callee->name + "'");
        if (callee->type.find('&') != string::npos)
            throw VulException("Timed HELPER '" + callee->name + "' must return a value or void");
        const string name = "__vul_pipeline_call_" + std::to_string(serial++);
        const string value = callee->type == "void" ? "" : name + "_result";
        const size_t declaration_line = result.lines.size();
        if (!value.empty()) result.append(callee->type + " " + value + ";", location);
        const size_t opening_line = result.lines.size();
        result.append("{", location);
        static const std::regex parameter(R"((.+?)\b([A-Za-z_]\w*)\s*)");
        vector<string> bindings;
        for (size_t index = 0; index < call.args.size(); ++index) {
            std::smatch declaration;
            if (!std::regex_match(callee->parameters[index], declaration, parameter) ||
                declaration[1].str().find('=') != string::npos)
                throw VulException("Timed HELPER parameters need explicit types and names");
            const auto type = stringop::trim(declaration[1].str());
            const auto temporary = name + "_arg_" + std::to_string(index);
            result.append(type + " " + temporary + " = (" + call.args[index] + ");", location);
            bindings.push_back(callee->parameters[index] + " = " + temporary + ";");
        }
        for (const auto& binding : bindings) result.append(binding, location);
        stack.push_back(callee->name);
        if (!emit(helpers, callee->body, callee->end - 1, module_config, result, &value, true) && !value.empty())
            throw VulException("Timed HELPER '" + callee->name + "' must return a value on every path");
        stack.pop_back();
        result.subtasks.push_back({declaration_line, opening_line, result.lines.size(), name, callee->type, value});
        result.append("}", location);
        if (!prefix.empty()) {
            if (returning) result.subtask_returns.push_back(result.lines.size());
            result.append(prefix + value + ";", location);
        }
    }
};

} // namespace

vector<VulTempPipeline> expandPipelineControl(InstantiationContext& ctx) {
    const Source helpers(ctx.temp.helper_codes, ctx.temp.helper_codes_debug);
    const auto functions = hasAnnotation(helpers.masked) ? findHelpers(helpers) : vector<Helper>{};
    Expansion expansion(helpers, functions, ctx.local_config_lib);
    if (!functions.empty()) {
        auto requirePipeline = [&](const vector<string>& lines, const string& entry) {
            if (expansion.hasTimedCall(joinCode(lines)))
                throw VulException("Timed HELPER may only be called from PIPELINE or another timed HELPER, found in " + entry);
        };
        for (const auto& block : ctx.temp.tick_blocks) requirePipeline(block, "TICK_IMPL");
        for (const auto& service : ctx.temp.services) {
            requirePipeline(service.codelines, "SERVICE '" + service.name + "'");
            requirePipeline({service.cond}, "ready condition of SERVICE '" + service.name + "'");
        }
        for (const auto& query : ctx.temp.queries)
            requirePipeline(query.codelines, "QUERY '" + query.name + "'");
        auto ordinary = helpers.code;
        for (const auto& helper : functions) {
            for (size_t pos = helper.start; pos < helper.end; ++pos)
                if (ordinary[pos] != '\n') ordinary[pos] = ' ';
        }
        for (size_t line = 0; line < helpers.starts.size(); ++line) {
            const auto start = helpers.starts[line];
            ctx.instance.helper_codes[line] = ordinary.substr(start, ordinary.find('\n', start) - start);
        }
    }
    auto pipelines = ctx.temp.pipelines;
    for (auto& pipeline : pipelines) {
        const Source source(pipeline.codelines, pipeline.codelines_debug);
        static const std::regex for_loop(R"(\bfor\s*\()");
        if (!expansion.hasTimedCall(source.masked) &&
            !(hasAnnotation(source.masked) && std::regex_search(source.masked, for_loop))) continue;
        VulErrorContextGuard guard("expanding PIPELINE '" + pipeline.name + "' at " +
            pipeline.declaration_loc.file + ":" + std::to_string(pipeline.declaration_loc.line));
        Output expanded;
        expansion.emit(source, 0, source.code.size(), ctx.local_config_lib, expanded);
        pipeline.codelines = std::move(expanded.lines);
        pipeline.codelines_debug = std::move(expanded.debug);
        pipeline.subtasks = std::move(expanded.subtasks);
        pipeline.subtask_returns = std::move(expanded.subtask_returns);
    }
    return pipelines;
}

} // namespace vulmodule::detail
