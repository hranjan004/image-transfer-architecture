// Two complete SoCs running the same firmware image, wired UART to UART. The Cu instance runs at
// 25 MHz and the iCEBreaker instance at 12 MHz, as on the real boards. The testbench plays the Mac:
// it injects CTRL frames and records everything each board transmits.
`timescale 1ns/1ps
module tb;
  reg clk_cu = 0, clk_ice = 0, rst_cu = 0, rst_ice = 0;
  always #20 clk_cu = ~clk_cu;
  always #41.667 clk_ice = ~clk_ice;
  wire cu_tx, ice_tx; reg mac_to_cu = 1, mac_to_ice = 1;
  wire trap_cu, trap_ice; wire [7:0] led_cu, led_ice;
  wire fbq_cu, fbq_ice, fbs_cu, fbs_ice; wire [13:0] fba_cu, fba_ice; wire [11:0] fbd_cu, fbd_ice;
  soc_core #(.BOARD_ID(1), .CLK_HZ(25000000), .UART_DIV(25), .US_DIV(25), .USE_SPRAM(0)) cu
    (.clk(clk_cu), .resetn(rst_cu), .trap(trap_cu), .uart_rx(ice_tx & mac_to_cu), .uart_tx(cu_tx), .led(led_cu),
     .fb_req(fbq_cu), .fb_addr(fba_cu), .fb_data(fbd_cu), .fb_sel(fbs_cu), .fb_ack(fbq_cu),
     .spi_sck(f_sck), .spi_cs_n(f_cs), .spi_mosi(f_mosi), .spi_miso(f_miso));
  wire f_sck, f_cs, f_mosi, f_miso;
  flash_model flash(.sck(f_sck), .cs_n(f_cs), .mosi(f_mosi), .miso(f_miso));
  soc_core #(.BOARD_ID(2), .CLK_HZ(12000000), .UART_DIV(12), .US_DIV(12), .USE_SPRAM(1), .EXT_INIT("build/ext_init.hex")) ice
    (.clk(clk_ice), .resetn(rst_ice), .trap(trap_ice), .uart_rx(cu_tx & mac_to_ice), .uart_tx(ice_tx), .led(led_ice),
     .fb_req(fbq_ice), .fb_addr(fba_ice), .fb_data(fbd_ice), .fb_sel(fbs_ice), .fb_ack(fbq_ice),
     .spi_sck(), .spi_cs_n(), .spi_mosi(), .spi_miso(1'b1));
  // framebuffer write capture (iCEBreaker side)
  integer ffb;
  always @(fbq_ice) if (rst_ice) $fwrite(ffb, "%0d %0d %0d\n", fbs_ice, fba_ice, fbd_ice);
  // UART monitors
  integer fcu, fice;
  initial begin fcu = $fopen("build/sim_cu_tx.hex", "w"); fice = $fopen("build/sim_ice_tx.hex", "w"); ffb = $fopen("build/sim_fb.txt", "w"); end
  reg [7:0] bc, bi; integer ic, ii;
  initial forever begin
    @(negedge cu_tx); #1500;
    for (ic = 0; ic < 8; ic = ic + 1) begin bc[ic] = cu_tx; #1000; end
    $fwrite(fcu, "%02x\n", bc);
  end
  initial forever begin
    @(negedge ice_tx); #1500;
    for (ii = 0; ii < 8; ii = ii + 1) begin bi[ii] = ice_tx; #1000; end
    $fwrite(fice, "%02x\n", bi);
  end
  // stimulus: bytes for each board from hex files, sent at 1 Mbaud
  reg [7:0] stim_cu [0:4095]; reg [7:0] stim_ice [0:4095]; integer n_cu, n_ice, k, j; integer run_ms;
  task automatic send_cu(input [7:0] b); integer i; begin mac_to_cu = 0; #1000; for (i = 0; i < 8; i = i + 1) begin mac_to_cu = b[i]; #1000; end mac_to_cu = 1; #1000; end endtask
  task automatic send_ice(input [7:0] b); integer i; begin mac_to_ice = 0; #1000; for (i = 0; i < 8; i = i + 1) begin mac_to_ice = b[i]; #1000; end mac_to_ice = 1; #1000; end endtask
  initial begin
    if (!$value$plusargs("ncu=%d", n_cu)) n_cu = 0;
    if (!$value$plusargs("nice=%d", n_ice)) n_ice = 0;
    if (!$value$plusargs("ms=%d", run_ms)) run_ms = 100;
    $readmemh("build/stim_cu.hex", stim_cu); $readmemh("build/stim_ice.hex", stim_ice);
    #1000 rst_cu = 1; rst_ice = 1;
    #200000;
    for (k = 0; k < n_ice; k = k + 1) begin send_ice(stim_ice[k]); if (stim_ice[k] == 0) #8000000; end   // frames to the iCEBreaker, spaced like the relay does
    #2000000;
    for (j = 0; j < n_cu; j = j + 1) begin send_cu(stim_cu[j]); if (stim_cu[j] == 0) #400000; end
    #(run_ms * 1000000.0);
    $display("trap_cu=%0d trap_ice=%0d led_cu=%02x led_ice=%02x", trap_cu, trap_ice, led_cu, led_ice);
    $fclose(fcu); $fclose(fice); $fclose(ffb);
    $finish;
  end
endmodule

// Minimal SPI flash model: command 0x03 read with a 24 bit address, 0xAB wake. Holds 32 KiB starting at 0x100000.
module flash_model(input sck, input cs_n, input mosi, output reg miso);
  reg [7:0] mem [0:32767]; reg [7:0] cmd; reg [23:0] addr; integer nbits; reg [7:0] outb;
  initial begin miso = 1; $readmemh("build/flash_img.hex", mem); end
  always @(posedge cs_n) nbits = 0;
  always @(negedge cs_n) nbits = 0;
  always @(posedge sck) if (!cs_n) begin
    if (nbits < 8) cmd = {cmd[6:0], mosi};
    else if (nbits < 32) addr = {addr[22:0], mosi};
    nbits = nbits + 1;
  end
  always @(negedge sck) if (!cs_n && cmd == 8'h03 && nbits >= 32) begin
    if ((nbits - 32) % 8 == 0) outb = mem[(addr - 24'h100000 + (nbits - 32) / 8) & 15'h7fff];
    miso = outb[7 - ((nbits - 32) % 8)];
  end
endmodule
