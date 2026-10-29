# Java concurrency

## synchronized and ReentrantLock

synchronized locks an object's monitor for a block and releases it automatically, even on an exception. ReentrantLock does the same job but adds tryLock with a timeout, interruptible waiting and optional fairness, at the cost of having to unlock in a finally block yourself.

## volatile and visibility

Without volatile, one thread may never see another thread's write to a field, because values can stay in a CPU cache or be reordered. volatile guarantees visibility and ordering for that field, but count++ on a volatile int is still not atomic; use AtomicInteger for that.

## ConcurrentHashMap

ConcurrentHashMap allows many threads to read and write without locking the whole map. Updates lock a single bin, and reads take no lock. computeIfAbsent runs the loading function at most once per key, which makes it a simple in-process cache, though the function must be short because it holds the bin.

## Thread pools

An ExecutorService reuses a fixed set of threads instead of starting one per task. Size CPU-bound pools near the core count and IO-bound pools larger. An unbounded queue hides overload until memory runs out; a bounded queue with a rejection policy pushes back instead.

## CompletableFuture

CompletableFuture chains asynchronous steps: thenApply transforms a result, thenCompose runs a dependent async call, and allOf waits for several. Without an executor argument the steps run on the common ForkJoinPool, which blocking IO can starve.
