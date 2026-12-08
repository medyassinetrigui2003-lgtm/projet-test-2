package com.example.orders;

import java.math.BigDecimal;
import java.util.Map;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;
import org.springframework.web.client.RestClientResponseException;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.server.ResponseStatusException;

@Component
public class InventoryClient {
    private final RestClient client;
    public record Reservation(String sku, int quantity, BigDecimal unitPrice) {}
    public InventoryClient(RestClient.Builder builder, @Value("${inventory.base-url}") String baseUrl) {
        client = builder.baseUrl(baseUrl).build();
    }
    public Reservation reserve(String sku, int quantity) {
        try {
            Reservation result = client.post().uri("/api/products/{sku}/reservations", sku)
                .body(Map.of("quantity", quantity)).retrieve().body(Reservation.class);
            if (result == null || !sku.equals(result.sku()) || quantity != result.quantity()
                || result.unitPrice() == null || result.unitPrice().signum() < 0) {
                throw new ResponseStatusException(HttpStatus.BAD_GATEWAY, "Invalid inventory response");
            }
            return result;
        } catch (RestClientResponseException ex) {
            if (ex.getStatusCode().value() == 404 || ex.getStatusCode().value() == 409) {
                throw new ResponseStatusException(ex.getStatusCode(), "Product unavailable", ex);
            }
            throw new ResponseStatusException(HttpStatus.BAD_GATEWAY, "Inventory returned an error", ex);
        } catch (ResourceAccessException ex) {
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, "Inventory unavailable", ex);
        } catch (RestClientException ex) {
            throw new ResponseStatusException(HttpStatus.BAD_GATEWAY, "Invalid inventory response", ex);
        }
    }
}
