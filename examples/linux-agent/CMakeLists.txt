cmake_minimum_required(VERSION 3.16)
project(linux_agent C)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_EXTENSIONS ON)

add_definitions(-D_GNU_SOURCE)
set(CMAKE_C_FLAGS "${CMAKE_C_FLAGS} -O2 -g -march=native -Wall -Wextra")

find_package(Threads REQUIRED)
find_library(RT_LIB rt)
find_library(DL_LIB dl)

add_executable(agent
  src/main.c
  src/net_loop.c
  src/worker.c
  src/filecache.c
  src/diag.c)

target_include_directories(agent PRIVATE src)
target_link_libraries(agent PRIVATE Threads::Threads ${RT_LIB} ${DL_LIB} socket)
