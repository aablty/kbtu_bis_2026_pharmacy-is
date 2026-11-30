# Use-Case Diagram — PillPoint

Rendered image: [`docs/diagrams/use-case.svg`](diagrams/use-case.svg)

Actors: **Customer**, **Pharmacist**, **Cashier**, **Admin** (4 actors, ≥ 3 required).

```mermaid
flowchart LR
    Customer(["Customer"])
    Pharmacist(["Pharmacist"])
    Cashier(["Cashier"])
    Admin(["Admin"])

    subgraph System["PillPoint System"]
        UC1(["Register / log in with OTP"])
        UC2(["Search medicines, orders & prescriptions"])
        UC3(["Browse & order medicines"])
        UC4(["Upload prescription"])
        UC5(["Review & approve/reject prescription"])
        UC6(["Process order (fulfill / cancel / refund)"])
        UC7(["Manage stock & categories"])
        UC8(["Manage user accounts & roles"])
        UC9(["Export medicines/orders to CSV"])
        UC10(["Receive low-stock / expiry alerts (email + WhatsApp)"])
    end

    Customer --> UC1
    Customer --> UC2
    Customer --> UC3
    Customer --> UC4

    Pharmacist --> UC1
    Pharmacist --> UC2
    Pharmacist --> UC5
    Pharmacist --> UC6
    Pharmacist --> UC7
    Pharmacist --> UC10

    Cashier --> UC1
    Cashier --> UC6

    Admin --> UC1
    Admin --> UC2
    Admin --> UC7
    Admin --> UC8
    Admin --> UC9
    Admin --> UC10
```
