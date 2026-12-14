// Shared role & permission predicates aligned with docs/shared/02-api-contracts.md §0

export function canActAsBuyer(actor) {
  if (!actor) return false;
  return actor.role === "STUDENT" || Boolean(actor.matric_no);
}

export function isVerifiedSupplier(actor) {
  if (!actor) return false;
  return Boolean(actor.supplier_id) && actor.supplier_status === "VERIFIED";
}

export function isAdminRole(actor) {
  return actor?.role === "ADMIN";
}
