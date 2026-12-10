---
name: performance-profiler-m60
description: Find why a program is slow or uses too much memory by measuring first, then fixing the biggest cost.
---
# Performance profiling
1. Define the target: what is slow, how slow, and how fast it should be. Measure a baseline.
2. Profile, do not guess: `python -m cProfile -s cumtime script.py` for CPU, `tracemalloc` for memory.
3. Fix only the top item. Typical wins: repeated work inside loops, reading a file or calling an API many times instead of once, loading big libraries at start-up instead of lazily.
4. On a low-RAM laptop, prefer lazy imports, generators over big lists, and closing cameras/streams the moment they are not needed.
5. Re-measure. Keep the change only if the number improved; report before and after.
