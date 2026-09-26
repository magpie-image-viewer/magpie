# SPDX-License-Identifier: GPL-3.0-or-later
# Optional compiled kernels for field/focus_abs.py and field/sharp.py (see r52fa.c, docs/INSTALL.md),
# and r52fb for field/fastbox.py / fastsharp.py / fastframe.py (see r52fb.c).
#   cmake -S field/native -B field/native/build -DCMAKE_BUILD_TYPE=Release
#   cmake --build field/native/build --config Release
# field/native.py and field/fastbox.py find the libraries in field/native/build/ (or build/Release/ with MSVC).
cmake_minimum_required(VERSION 3.10)
project(r52fa C)
if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
  set(CMAKE_BUILD_TYPE Release)
endif()
option(R52FA_NATIVE "tune for this machine's CPU (-march=native)" ON)
find_library(M_LIB m)
foreach(t r52fa r52fb)
  add_library(${t} SHARED ${t}.c)
  set_target_properties(${t} PROPERTIES C_VISIBILITY_PRESET hidden)
  if(MSVC)
    # /fp:precise does not contract a * b + c into a fused multiply-add
    target_compile_options(${t} PRIVATE /O2 /fp:precise)
  else()
    # no fused multiply-add: the results must match numpy bit for bit
    target_compile_options(${t} PRIVATE -O3 -ffp-contract=off)
    if(R52FA_NATIVE)
      target_compile_options(${t} PRIVATE -march=native)
    endif()
    if(M_LIB)
      target_link_libraries(${t} PRIVATE ${M_LIB})
    endif()
  endif()
endforeach()
