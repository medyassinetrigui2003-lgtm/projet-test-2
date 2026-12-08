package com.example.inventory;

import jakarta.validation.Valid;
import jakarta.validation.constraints.Min;
import org.springframework.http.HttpStatus;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;
import java.math.BigDecimal;
import java.util.List;

@RestController
@RequestMapping("/api/products")
public class InventoryController {
    private final ProductRepository products;
    public InventoryController(ProductRepository products) { this.products = products; }
    public record ReservationRequest(@Min(1) int quantity) {}
    public record Reservation(String sku, int quantity, BigDecimal unitPrice) {}

    @GetMapping
    public List<Product> list() { return products.findAll(); }

    @GetMapping("/{sku}")
    public Product get(@PathVariable String sku) {
        return products.findById(sku).orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "Unknown product"));
    }

    @PostMapping("/{sku}/reservations")
    @Transactional
    public Reservation reserve(@PathVariable String sku, @Valid @RequestBody ReservationRequest request) {
        Product product = products.findForReservation(sku)
            .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "Unknown product"));
        if (product.stock < request.quantity()) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "Insufficient stock");
        }
        product.stock -= request.quantity();
        return new Reservation(sku, request.quantity(), product.price);
    }
}
