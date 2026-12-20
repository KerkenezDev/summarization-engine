# dependencies

find_package(Threads REQUIRED)

# third-party

# ...

# flags

llama_add_compile_flags()

# tools

option(KERKENEZ_BUILD_BENCH "kerkenez: also build llama-bench" OFF)

if (EMSCRIPTEN)
else()
    if (KERKENEZ_BUILD_BENCH)
        add_subdirectory(llama-bench)
    endif()
    add_subdirectory(mtmd)
    if (LLAMA_BUILD_SERVER)
        add_subdirectory(ui)
        add_subdirectory(server)
    endif()
endif()
