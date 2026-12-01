// iCEBreaker V1.1a (iCE40 UP5K SG48). 12 MHz CPU clock, 25.125 MHz pixel clock from the PLL,
// 12 bit DVI Pmod on P1A/P1B showing the decoded image and its HSV edge image.
module top_ice(input clk, input usb_rx, output usb_tx, output led_r_n, output led_g_n,
  output dvi_clk, output dvi_hs, output dvi_vs, output dvi_de, output [3:0] dvi_r, output [3:0] dvi_g, output [3:0] dvi_b);
  wire cpu_clk, pix_clk, locked;
  SB_PLL40_2_PAD #(.FEEDBACK_PATH("SIMPLE"), .DIVR(4'd0), .DIVF(7'd66), .DIVQ(3'd5), .FILTER_RANGE(3'd1))
    pll(.PACKAGEPIN(clk), .PLLOUTGLOBALA(cpu_clk), .PLLOUTGLOBALB(pix_clk), .LOCK(locked), .RESETB(1'b1), .BYPASS(1'b0));
  reg [20:0] por = 0;   // about 85 ms of reset: block RAM contents are not reliable immediately after configuration
  always @(posedge cpu_clk) if (!(&por)) por <= por + 21'd1;
  wire resetn = &por;
  reg [2:0] pix_ready = 0;
  always @(posedge pix_clk or negedge locked) if (!locked) pix_ready <= 0; else pix_ready <= {pix_ready[1:0], 1'b1};
  wire trap; wire [7:0] led; wire fb_req, fb_ack, fb_sel; wire [13:0] fb_addr; wire [11:0] fb_data;
  soc_core #(.BOARD_ID(2), .CLK_HZ(12000000), .UART_DIV(12), .US_DIV(12), .USE_SPRAM(1)) soc(
    .clk(cpu_clk), .resetn(resetn), .trap(trap), .uart_rx(usb_rx), .uart_tx(soc_tx), .led(led),
    .fb_req(fb_req), .fb_addr(fb_addr), .fb_data(fb_data), .fb_sel(fb_sel), .fb_ack(fb_ack),
    .spi_sck(), .spi_cs_n(), .spi_mosi(), .spi_miso(1'b1));
  wire soc_tx; assign usb_tx = soc_tx & !trap;   // a trapped CPU holds the line low, which the Mac sees as a break
  wire hs, vs, de; wire [3:0] r, g, b;
  video vid(.pix_clk(pix_clk), .pix_reset(!pix_ready[2]), .fb_req(fb_req), .fb_addr(fb_addr), .fb_data(fb_data), .fb_sel(fb_sel), .fb_ack(fb_ack),
    .hs(hs), .vs(vs), .de(de), .red(r), .green(g), .blue(b));
  assign dvi_hs = hs; assign dvi_vs = vs; assign dvi_de = de; assign dvi_r = r; assign dvi_g = g; assign dvi_b = b;
  SB_IO #(.PIN_TYPE(6'b010000)) clock_out(.PACKAGE_PIN(dvi_clk), .OUTPUT_CLK(pix_clk), .D_OUT_0(1'b0), .D_OUT_1(1'b1));
  assign led_g_n = !led[0];
  assign led_r_n = !trap;
endmodule
