package com.example.orders;

import jakarta.persistence.*;
import java.math.BigDecimal;
import java.util.UUID;

@Entity
@Table(name = "purchase_orders")
public class PurchaseOrder {
    @Id public UUID id;
    public String sku;
    public int quantity;
    public BigDecimal total;
    public String status;
    protected PurchaseOrder() {}
    public PurchaseOrder(String sku, int quantity, BigDecimal total) {
        this.id = UUID.randomUUID(); this.sku = sku; this.quantity = quantity;
        this.total = total; this.status = "CONFIRMED";
    }
}
