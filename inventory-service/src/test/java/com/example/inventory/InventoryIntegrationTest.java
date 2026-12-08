package com.example.inventory;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.transaction.annotation.Transactional;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest
@AutoConfigureMockMvc
@Transactional
class InventoryIntegrationTest {
    @Autowired MockMvc mvc;

    @Test void reservationDecreasesStock() throws Exception {
        mvc.perform(post("/api/products/LAPTOP-001/reservations").contentType(MediaType.APPLICATION_JSON)
            .content("{\"quantity\":2}"))
            .andExpect(status().isOk()).andExpect(jsonPath("$.unitPrice").value(2500));
        mvc.perform(get("/api/products/LAPTOP-001"))
            .andExpect(status().isOk()).andExpect(jsonPath("$.stock").value(8));
    }
    @Test void insufficientStockDoesNotChangeStock() throws Exception {
        mvc.perform(post("/api/products/LAPTOP-001/reservations").contentType(MediaType.APPLICATION_JSON)
            .content("{\"quantity\":11}")) .andExpect(status().isConflict());
        mvc.perform(get("/api/products/LAPTOP-001"))
            .andExpect(status().isOk()).andExpect(jsonPath("$.stock").value(10));
    }
    @Test void unknownProductReturns404() throws Exception {
        mvc.perform(post("/api/products/UNKNOWN/reservations").contentType(MediaType.APPLICATION_JSON)
            .content("{\"quantity\":1}")) .andExpect(status().isNotFound());
    }
    @Test void zeroQuantityIsRejected() throws Exception {
        mvc.perform(post("/api/products/LAPTOP-001/reservations").contentType(MediaType.APPLICATION_JSON)
            .content("{\"quantity\":0}")) .andExpect(status().isBadRequest());
    }
}
