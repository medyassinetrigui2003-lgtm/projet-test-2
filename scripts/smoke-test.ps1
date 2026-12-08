param([int]$InventoryPort = 18081, [int]$OrderPort = 18082)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
if (!$env:JAVA_HOME) { throw 'Set JAVA_HOME to your JDK 17+ directory before running this script.' }
$java = Join-Path $env:JAVA_HOME 'bin/java.exe'
if (!(Test-Path $java)) { throw 'JAVA_HOME must point to a JDK containing bin/java.exe.' }
$inventoryJar = Join-Path $projectRoot 'inventory-service/target/inventory-service-1.0.0-SNAPSHOT.jar'
$orderJar = Join-Path $projectRoot 'order-service/target/order-service-1.0.0-SNAPSHOT.jar'
if (!(Test-Path $inventoryJar) -or !(Test-Path $orderJar)) { throw 'Build the project first: mvn clean verify' }
$inventoryProcess = $null
$orderProcess = $null
function Wait-Ready([string]$Url, $Process, [bool]$Accept404 = $false) {
    $deadline = (Get-Date).AddSeconds(60)
    while ((Get-Date) -lt $deadline) {
        if ($Process.HasExited) { throw 'Service exited during startup. Check the console output.' }
        try { Invoke-RestMethod $Url -TimeoutSec 2 | Out-Null; return } catch {
            if ($Accept404 -and $_.Exception.Response -and [int]$_.Exception.Response.StatusCode -eq 404) { return }
        }
        Start-Sleep -Milliseconds 500
    }
    throw "Service did not become ready: $Url"
}
function Assert-Status([string]$Url, [string]$Body, [int]$Expected) {
    $actual = 0
    try {
        $response = Invoke-WebRequest -UseBasicParsing -Method Post -Uri $Url -ContentType 'application/json' -Body $Body
        $actual = [int]$response.StatusCode
    } catch {
        if ($null -eq $_.Exception.Response) { throw }
        $actual = [int]$_.Exception.Response.StatusCode
    }
    if ($actual -ne $Expected) { throw "Expected HTTP $Expected, got $actual" }
}
try {
    # Fail before launching if either requested port is already in use.
    foreach ($port in @($InventoryPort, $OrderPort)) {
        $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $port)
        try { $listener.Start() } finally { $listener.Stop() }
    }
    if ($InventoryPort -eq $OrderPort) { throw 'Use different ports for the two services.' }
    $inventoryProcess = Start-Process -FilePath $java -ArgumentList @('-jar', ('"' + $inventoryJar + '"'), "--server.port=$InventoryPort") -PassThru -WindowStyle Hidden
    Wait-Ready "http://localhost:$InventoryPort/api/products" $inventoryProcess
    $orderProcess = Start-Process -FilePath $java -ArgumentList @('-jar', ('"' + $orderJar + '"'), "--server.port=$OrderPort", "--inventory.base-url=http://localhost:$InventoryPort") -PassThru -WindowStyle Hidden
    Wait-Ready "http://localhost:$OrderPort/api/orders/00000000-0000-0000-0000-000000000000" $orderProcess $true
    $orderUrl = "http://localhost:$OrderPort/api/orders"
    $order = Invoke-RestMethod -Method Post -Uri $orderUrl -ContentType 'application/json' -Body '{"sku":"LAPTOP-001","quantity":2}'
    if ($order.status -ne 'CONFIRMED' -or $order.total -ne 5000) { throw 'Unexpected order result' }
    $saved = Invoke-RestMethod "$orderUrl/$($order.id)"
    if ($saved.id -ne $order.id) { throw 'Order was not persisted' }
    $product = Invoke-RestMethod "http://localhost:$InventoryPort/api/products/LAPTOP-001"
    if ($product.stock -ne 8) { throw 'Reservation did not update stock' }
    Assert-Status $orderUrl '{"sku":"SCREEN-001","quantity":1}' 409
    Assert-Status $orderUrl '{"sku":"UNKNOWN","quantity":1}' 404
    Assert-Status $orderUrl '{"sku":"LAPTOP-001","quantity":0}' 400
    Stop-Process -Id $inventoryProcess.Id
    $inventoryProcess.WaitForExit()
    Assert-Status $orderUrl '{"sku":"LAPTOP-001","quantity":1}' 503
    Write-Host 'PASS: order persistence, total, stock update, 409, 404, 400, and real inventory outage (503).'
} finally {
    if ($orderProcess -and !$orderProcess.HasExited) { Stop-Process -Id $orderProcess.Id }
    if ($inventoryProcess -and !$inventoryProcess.HasExited) { Stop-Process -Id $inventoryProcess.Id }
}
