import type {
  AdminUserListResponse,
  AdminUserUpdate,
  AdminUserView,
  Batch,
  BatchInput,
  CategoryInput,
  MedicineInput,
  Supplier,
  SupplierInput,
} from "./admin-types";
import type { UserRole } from "./auth-types";
import type { Category, Medicine } from "./catalog-types";
import { apiClient } from "./client";

// Writes are admin-only on the server; reads of categories/medicines are public (catalogEndpoints).
export const adminEndpoints = {
  suppliers: {
    list: () => apiClient.get<Supplier[]>("/suppliers").then((r) => r.data),
    create: (body: SupplierInput) =>
      apiClient.post<Supplier>("/suppliers", body).then((r) => r.data),
    update: (id: number, body: SupplierInput) =>
      apiClient.put<Supplier>(`/suppliers/${id}`, body).then((r) => r.data),
    remove: (id: number) => apiClient.delete(`/suppliers/${id}`),
  },
  categories: {
    create: (body: CategoryInput) =>
      apiClient.post<Category>("/categories", body).then((r) => r.data),
    update: (id: number, body: CategoryInput) =>
      apiClient.put<Category>(`/categories/${id}`, body).then((r) => r.data),
    remove: (id: number) => apiClient.delete(`/categories/${id}`),
  },
  medicines: {
    create: (body: MedicineInput) =>
      apiClient.post<Medicine>("/medicines", body).then((r) => r.data),
    update: (id: number, body: MedicineInput) =>
      apiClient.put<Medicine>(`/medicines/${id}`, body).then((r) => r.data),
    remove: (id: number) => apiClient.delete(`/medicines/${id}`),
    exportCsv: (params: {
      q?: string;
      category_id?: number;
      requires_prescription?: boolean;
    }) =>
      apiClient
        .get<Blob>("/medicines/export", { params, responseType: "blob" })
        .then((r) => r.data),
  },
  // Create is admin/pharmacist on the server.
  batches: {
    create: (body: BatchInput) =>
      apiClient.post<Batch>("/batches", body).then((r) => r.data),
  },
  users: {
    list: (params: {
      q?: string;
      role?: UserRole;
      limit: number;
      offset: number;
    }) =>
      apiClient
        .get<AdminUserListResponse>("/admin/users", { params })
        .then((r) => r.data),
    update: (id: number, body: AdminUserUpdate) =>
      apiClient
        .patch<AdminUserView>(`/admin/users/${id}`, body)
        .then((r) => r.data),
  },
};
