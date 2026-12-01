cmake_minimum_required(VERSION 3.25)
project(test-stduuid LANGUAGES CXX)

find_package(stduuid 1.2.3 CONFIG REQUIRED)

add_executable(test-stduuid test-stduuid.cpp)
target_link_libraries(test-stduuid PRIVATE stduuid)
