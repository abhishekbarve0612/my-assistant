package dev.bazaar.users;

/** What a user may do. Customers shop; admins also manage the catalog. */
public enum Role {
    CUSTOMER,
    ADMIN;

    public boolean canManageCatalog() {
        return this == ADMIN;
    }
}
