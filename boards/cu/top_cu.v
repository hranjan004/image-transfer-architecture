// Alchitry Cu V2 (iCE40 HX8K CB132). 100 MHz oscillator divided by four gives the 25 MHz CPU clock.
module top_cu(input clk, input rst_n, input usb_rx, output usb_tx, output [7:0] led,
  output flash_sck, output flash_cs_n, output flash_mosi, input flash_miso);
  reg [1:0] div = 0;
  always @(posedge clk) div <= div + 2'd1;
  wire cpu_clk;
  SB_GB gb(.USER_SIGNAL_TO_GLOBAL_BUFFER(div[1]), .GLOBAL_BUFFER_OUTPUT(cpu_clk));
  reg [20:0] por = 0; reg [2:0] rs = 0;   // about 85 ms of reset after configuration
  always @(posedge cpu_clk) begin
    rs <= {rs[1:0], rst_n};
    if (!rs[2]) por <= 0; else if (!(&por)) por <= por + 21'd1;
  end
  wire resetn = &por;
  wire trap; wire [7:0] l; wire fb_req;
  soc_core #(.BOARD_ID(1), .CLK_HZ(25000000), .UART_DIV(25), .US_DIV(25), .USE_SPRAM(0)) soc(
    .clk(cpu_clk), .resetn(resetn), .trap(trap), .uart_rx(usb_rx), .uart_tx(usb_tx), .led(l),
    .fb_req(fb_req), .fb_addr(), .fb_data(), .fb_sel(), .fb_ack(fb_req),
    .spi_sck(flash_sck), .spi_cs_n(flash_cs_n), .spi_mosi(flash_mosi), .spi_miso(flash_miso));
  assign led = trap ? 8'hff : l;
endmodule
