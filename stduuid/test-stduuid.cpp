#include "stduuid/uuid.h"

#include <cstdio>
#include <random>
#include <span>

int main()
{
  auto engine = std::mt19937{std::random_device{}()};
  auto generate = uuids::uuid_random_generator{engine};
  const auto id = generate();
  if (id.is_nil() || id.version() != uuids::uuid_version::random_number_based)
  {
    std::puts("random uuid is wrong");
    return 1;
  }

  const auto parsed = uuids::uuid::from_string(uuids::to_string(id));
  if (!parsed || *parsed != id)
  {
    std::puts("round trip failed");
    return 1;
  }

  const std::span<std::byte const, 16> bytes = id.as_bytes();
  if (bytes.size() != 16)
  {
    std::puts("as_bytes is not a std::span of 16");
    return 1;
  }

  std::puts(uuids::to_string(id).c_str());
  return 0;
}
