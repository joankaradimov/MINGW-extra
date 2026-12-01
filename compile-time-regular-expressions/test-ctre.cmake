cmake_minimum_required(VERSION 3.25)
project(test-ctre LANGUAGES CXX)

find_package(ctre 3.11 CONFIG REQUIRED)

add_executable(test-ctre test-ctre.cpp)
target_link_libraries(test-ctre PRIVATE ctre::ctre)
