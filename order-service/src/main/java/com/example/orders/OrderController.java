package com.example.orders;

import jakarta.validation.Valid;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import java.math.BigDecimal;
import java.net.URI;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/orders")
public class OrderController {
    private final OrderRepository orders;
    private final InventoryClient inventory;
    public OrderController(OrderRepository orders, InventoryClient inventory) {
        this.orders = orders; this.inventory = inventory;
    }
    public record CreateOrder(@NotBlank String sku, @Min(1) int quantity) {}
    @PostMapping
    public ResponseEntity<PurchaseOrder> create(@Valid @RequestBody CreateOrder request) {
        var reservation = inventory.reserve(request.sku(), request.quantity());
        var order = orders.save(new PurchaseOrder(request.sku(), request.quantity(),
            reservation.unitPrice().multiply(BigDecimal.valueOf(request.quantity()))));
        return ResponseEntity.created(URI.create("/api/orders/" + order.id)).body(order);
    }
    @GetMapping("/{id}")
    public PurchaseOrder get(@PathVariable UUID id) {
        return orders.findById(id).orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "Unknown order"));
    }
}
