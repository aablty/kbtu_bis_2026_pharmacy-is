export interface SearchMedicineResult {
  medicine_id: number;
  name: string;
  manufacturer: string | null;
  price: string;
}

export interface SearchOrderResult {
  order_id: number;
  status: string;
  total_amount: string;
  created_at: string;
}

export interface SearchPrescriptionResult {
  prescription_id: number;
  status: string;
  created_at: string;
}

export interface SearchResults {
  medicines: SearchMedicineResult[];
  orders: SearchOrderResult[];
  prescriptions: SearchPrescriptionResult[];
}
