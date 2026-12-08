package com.example.inventory;

import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Version;
import java.math.BigDecimal;

@Entity
public class Product {
    @Id public String sku;
    public String name;
    public BigDecimal price;
    public int stock;
    @Version private Long version;
    protected Product() {}
}
