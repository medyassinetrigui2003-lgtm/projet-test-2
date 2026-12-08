package com.example.orders;

import java.io.IOException;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.client.AutoConfigureMockRestServiceServer;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.test.web.servlet.MockMvc;
import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.requestTo;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.method;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.content;
import static org.springframework.test.web.client.response.MockRestResponseCreators.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest
@AutoConfigureMockMvc
@AutoConfigureMockRestServiceServer
class OrderIntegrationTest {
    @Autowired MockMvc mvc;
    @Autowired MockRestServiceServer inventory;
    @Autowired OrderRepository orders;
    @BeforeEach void reset() { inventory.reset(); orders.deleteAll(); }

    @Test void createsAndReadsOrderWithCorrectTotal() throws Exception {
        inventory.expect(requestTo("http://localhost:8081/api/products/LAPTOP-001/reservations"))
            .andExpect(method(HttpMethod.POST)).andExpect(content().json("{\"quantity\":2}"))
            .andRespond(withSuccess("{\"sku\":\"LAPTOP-001\",\"quantity\":2,\"unitPrice\":2500}", MediaType.APPLICATION_JSON));
        String location = mvc.perform(post("/api/orders").contentType(MediaType.APPLICATION_JSON)
            .content("{\"sku\":\"LAPTOP-001\",\"quantity\":2}"))
            .andExpect(status().isCreated()).andExpect(jsonPath("$.total").value(5000))
            .andExpect(jsonPath("$.status").value("CONFIRMED"))
            .andReturn().getResponse().getHeader("Location");
        mvc.perform(get(location)).andExpect(status().isOk()).andExpect(jsonPath("$.quantity").value(2));
        assertThat(orders.count()).isEqualTo(1);
        inventory.verify();
    }
    @Test void insufficientStockDoesNotPersistOrder() throws Exception {
        inventory.expect(requestTo("http://localhost:8081/api/products/LAPTOP-001/reservations"))
            .andExpect(method(HttpMethod.POST)).andExpect(content().json("{\"quantity\":2}"))
            .andRespond(withStatus(HttpStatus.CONFLICT));
        createExpecting(409);
    }
    @Test void unknownProductDoesNotPersistOrder() throws Exception {
        inventory.expect(requestTo("http://localhost:8081/api/products/LAPTOP-001/reservations"))
            .andRespond(withStatus(HttpStatus.NOT_FOUND));
        createExpecting(404);
    }
    @Test void remoteServerFailureReturns502() throws Exception {
        inventory.expect(requestTo("http://localhost:8081/api/products/LAPTOP-001/reservations"))
            .andRespond(withServerError());
        createExpecting(502);
    }
    @Test void connectionFailureReturns503() throws Exception {
        inventory.expect(requestTo("http://localhost:8081/api/products/LAPTOP-001/reservations"))
            .andRespond(withException(new IOException("Connection refused")));
        createExpecting(503);
    }
    @Test void incompatibleResponseDoesNotPersistOrder() throws Exception {
        inventory.expect(requestTo("http://localhost:8081/api/products/LAPTOP-001/reservations"))
            .andRespond(withSuccess("{\"sku\":\"WRONG-SKU\",\"quantity\":2,\"unitPrice\":2500}", MediaType.APPLICATION_JSON));
        createExpecting(502);
    }
    @Test void invalidQuantityNeverCallsInventory() throws Exception {
        mvc.perform(post("/api/orders").contentType(MediaType.APPLICATION_JSON)
            .content("{\"sku\":\"LAPTOP-001\",\"quantity\":0}")) .andExpect(status().isBadRequest());
        assertThat(orders.count()).isZero();
        inventory.verify();
    }
    @Test void malformedResponseReturns502() throws Exception {
        inventory.expect(requestTo("http://localhost:8081/api/products/LAPTOP-001/reservations"))
            .andRespond(withSuccess("not-json", MediaType.APPLICATION_JSON));
        createExpecting(502);
    }
    private void createExpecting(int statusCode) throws Exception {
        mvc.perform(post("/api/orders").contentType(MediaType.APPLICATION_JSON)
            .content("{\"sku\":\"LAPTOP-001\",\"quantity\":2}")) .andExpect(status().is(statusCode));
        assertThat(orders.count()).isZero();
        inventory.verify();
    }
}
