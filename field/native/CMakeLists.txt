# Optional compiled kernels for field/focus_abs.py and field/sharp.py (see r52fa.c, docs/INSTALL.md).
#   cmake -S field/native -B field/native/build -DCMAKE_BUILD_TYPE=Release
#   cmake --build field/native/build --config Release
# field/native.py finds the library in field/native/build/ (or build/Release/ with MSVC).
cmake_minimum_required(VERSION 3.10)
project(r52fa C)
if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
  set(CMAKE_BUILD_TYPE Release)
endif()
add_library(r52fa SHARED r52fa.c)
set_target_properties(r52fa PROPERTIES C_VISIBILITY_PRESET hidden)
if(MSVC)
  # /fp:precise does not contract a * b + c into a fused multiply-add
  target_compile_options(r52fa PRIVATE /O2 /fp:precise)
else()
  # no fused multiply-add: the results must match numpy bit for bit
  target_compile_options(r52fa PRIVATE -O3 -ffp-contract=off)
  option(R52FA_NATIVE "tune for this machine's CPU (-march=native)" ON)
  if(R52FA_NATIVE)
    target_compile_options(r52fa PRIVATE -march=native)
  endif()
endif()
