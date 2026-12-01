#include <ctre.hpp>
#include <ctre-unicode.hpp>

#include <cstdio>
#include <string_view>

static_assert(ctre::match<"[a-z]+([0-9]+)">("abc123"));

int main(int argc, char** argv)
{
  // Runtime input, so the matcher is not folded away at compile time.
  const std::string_view input = argc > 1 ? argv[1] : "2026.2-RC3";
  const auto m = ctre::match<"([0-9]{4})\\.([0-9]+)(?:-RC([0-9]+))?">(input);
  if (!m || m.get<1>() != "2026" || m.get<2>() != "2" || m.get<3>() != "3")
  {
    std::puts("version match failed");
    return 1;
  }

  const auto u = ctre::match<"\\p{Lu}\\p{Ll}+">(std::u8string_view{u8"École"});
  if (!u)
  {
    std::puts("unicode match failed");
    return 1;
  }

  std::puts("ok");
  return 0;
}
