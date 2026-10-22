# Spring transactions

## Propagation
REQUIRED joins the caller's transaction or starts one. REQUIRES_NEW suspends the caller's transaction and always starts a new one, so its commit does not depend on the caller. NESTED uses a savepoint inside the caller's transaction.

## Self-invocation
@Transactional works through a proxy. A method calling another @Transactional method on the same bean bypasses the proxy, so the inner annotation has no effect.

## Rollback rules
By default only unchecked exceptions (RuntimeException and Error) roll back. Use rollbackFor to roll back on a checked exception.
