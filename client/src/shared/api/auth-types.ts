export type UserRole = "admin" | "pharmacist" | "cashier" | "customer";

export interface TokenPair {
  access_token: string;
  refresh_token: string;
  token_type: string;
}

export interface UserProfile {
  user_id: number;
  email: string;
  full_name: string | null;
  phone: string | null;
  role: UserRole;
  is_active: boolean;
  notify_email: boolean;
  notify_whatsapp: boolean;
}

export interface RegisterResponse {
  user_id: number;
  email: string;
  message: string;
}

export interface MessageResponse {
  message: string;
}

export interface UserSearchResult {
  user_id: number;
  full_name: string | null;
  email: string;
}
