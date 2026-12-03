# Synthetic client fixture evidence

All images, questions and answer text are synthetic. The endpoint was loopback only. These are actual outputs of benchmark.replay, not hand-authored event records. The tiny duration/rate, two-image cohort and in-memory future deadline overrides are test-only. They cannot support a serving-performance or campaign acceptance claim.

fixture-index.json maps each run to the common frozen manifest. success-a and success-b share exactly the same request sequence. usage-missing completes SSE without token usage; error-finish has HTTP 200, usage and DONE but an invalid finish reason and stays failed; timeout hangs until each request timeout; early-cutoff retains unfinished and never-dispatched requests.
