# Spring Boot notes

## Bean scopes

Beans are singletons by default: one instance per application context, shared by every caller, so they must not hold per-request state in fields. Prototype scope makes a new instance at each injection, and request scope gives one per HTTP request through a proxy.

## @Transactional proxies

@Transactional works through a proxy around the bean. A call from one method to another inside the same class skips the proxy, so the inner method's annotation is ignored. Only unchecked exceptions roll back by default; add rollbackFor for checked ones.

## Auto-configuration

Spring Boot looks at the classpath and your properties and configures beans you didn't declare, such as a DataSource when a JDBC driver is present. Each auto-configuration backs off when you define your own bean of that type. The conditions report from --debug shows which ones applied and why.

## Profiles and properties

Profiles switch configuration between environments: application-dev.yml loads only when the dev profile is active. Property values resolve in order, with command-line arguments and environment variables overriding the files, which is how secrets stay out of the repository.

## Actuator health checks

Actuator adds endpoints such as /actuator/health and /actuator/metrics. Health combines indicators for the database, disk and other dependencies; a load balancer can use the readiness group to stop sending traffic while the app warms up.
