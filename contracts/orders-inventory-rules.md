# Orders and Inventory behavior

- The order input has a SKU and an integer quantity. Quantity below one yields HTTP 400 before any Inventory call. Omit the Inventory mock for this case.
- For a valid order, Orders sends the quantity to Inventory using the SKU in the reservation path. A valid reservation returns HTTP 200 with the same SKU and quantity and an integer unit price.
- On success Orders returns HTTP 201 and saves one order. The response includes the SKU, quantity, total, and status CONFIRMED. The total is the quantity multiplied by the unit price. Use a quantity greater than one to verify multiplication. Enable read-back to verify the saved order.
- Inventory returns HTTP 404 for an unknown product and HTTP 409 for insufficient stock. Orders propagates those statuses. Inventory HTTP 500, malformed JSON, or a reservation inconsistent with the order yields HTTP 502. A connection failure yields HTTP 503. No failing order is saved.
- In the scenario format, an Inventory mock supplies an HTTP status with an optional JSON or raw body, or supplies only an I/O error string. The expected response can include flat JSON field assertions and a check that the saved order is readable.
