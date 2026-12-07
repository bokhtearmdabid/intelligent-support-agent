const STAFF_ROLES = new Set(["support_agent", "admin"]);
export const isStaff = (user) => STAFF_ROLES.has(user?.role);