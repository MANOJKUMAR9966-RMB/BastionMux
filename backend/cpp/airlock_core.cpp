#include <iostream>
#include <string>
#include <unordered_map>
#include <cmath>
#include <sstream>
#include <cctype>
#include <vector>

double shannon_entropy(const std::string& s) {
    if (s.empty()) return 0.0;
    std::unordered_map<char, int> freq;
    for (char c : s) freq[c]++;
    double ent = 0.0;
    double len = static_cast<double>(s.size());
    for (const auto& p : freq) {
        double prob = p.second / len;
        ent -= prob * std::log2(prob);
    }
    return ent;
}

bool luhn_valid(const std::string& digits) {
    if (digits.size() < 13 || digits.size() > 19) return false;
    int sum = 0;
    bool alt = false;
    for (int i = static_cast<int>(digits.size()) - 1; i >= 0; --i) {
        int n = digits[i] - '0';
        if (alt) {
            n *= 2;
            if (n > 9) n -= 9;
        }
        sum += n;
        alt = !alt;
    }
    return (sum % 10 == 0);
}

std::string scan_text_json(const std::string& text) {
    std::vector<std::string> high_entropy_tokens;
    std::vector<std::string> luhn_cards;

    std::string token;
    for (size_t i = 0; i <= text.size(); ++i) {
        char c = (i < text.size()) ? text[i] : ' ';
        if (std::isalnum(static_cast<unsigned char>(c)) || c == '_' || c == '-' || c == '.') {
            token += c;
        } else {
            if (token.size() >= 20 && shannon_entropy(token) >= 3.8) {
                high_entropy_tokens.push_back(token);
            }
            token.clear();
        }
    }

    std::string digits;
    for (size_t i = 0; i <= text.size(); ++i) {
        char c = (i < text.size()) ? text[i] : 'x';
        if (std::isdigit(static_cast<unsigned char>(c))) {
            digits += c;
        } else if (c == '-' || c == ' ') {
            continue;
        } else {
            if (digits.size() >= 13 && digits.size() <= 19 && luhn_valid(digits)) {
                luhn_cards.push_back(digits);
            }
            digits.clear();
        }
    }

    std::ostringstream out;
    out << "{\"high_entropy\":[";
    for (size_t i = 0; i < high_entropy_tokens.size(); ++i) {
        if (i) out << ",";
        out << "\"" << high_entropy_tokens[i] << "\"";
    }
    out << "],\"cards\":[";
    for (size_t i = 0; i < luhn_cards.size(); ++i) {
        if (i) out << ",";
        out << "\"" << luhn_cards[i] << "\"";
    }
    out << "]}";
    return out.str();
}

int main(int argc, char* argv[]) {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);

    bool daemon_mode = (argc > 1 && std::string(argv[1]) == "--daemon");
    if (daemon_mode) {
        std::string line;
        while (std::getline(std::cin, line)) {
            if (!line.empty() && line.back() == '\r') line.pop_back();
            if (line == "__BastionMux_QUIT__") break;
            std::cout << scan_text_json(line) << '\n' << std::flush;
        }
        return 0;
    }

    std::stringstream buffer;
    buffer << std::cin.rdbuf();
    std::cout << scan_text_json(buffer.str());
    return 0;
}
