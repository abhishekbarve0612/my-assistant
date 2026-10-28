# Transactions in Spring

## @Transactional

Spring's @Transactional annotation wraps a method in a database transaction through a proxy. The transaction commits when the method returns and rolls back when it throws an unchecked exception. By default, checked exceptions do not cause a rollback.

## The self-invocation trap

Because the transaction is applied by a proxy, calling a @Transactional method from another method of the same class bypasses the proxy, and no new transaction starts. Moving the method to another bean, or injecting the bean into itself, fixes it.

## Propagation

REQUIRED, the default, joins an existing transaction or starts a new one. REQUIRES_NEW suspends the current transaction and starts a fresh one, which is useful for audit logs that must be saved even when the main work fails.

## Isolation

Isolation levels trade consistency for concurrency. READ COMMITTED prevents dirty reads; REPEATABLE READ also prevents non-repeatable reads; SERIALIZABLE prevents phantom reads but blocks the most.
