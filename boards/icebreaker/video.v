// 640x480 DVI output of two 128x128 images, each shown twice enlarged: the decoded grayscale image on the
// left and the HSV edge image on the right. Each lives in one SPRAM block in the pixel clock domain.
// CPU side writes arrive through a toggle handshake and steal a single pixel cycle. The 12 bit Pmod has
// four bits per colour, so the eight bit gray samples are ordered-dithered (4x4 Bayer) down to four.
module video(input pix_clk, input pix_reset,
  input fb_req, input [13:0] fb_addr, input [11:0] fb_data, input fb_sel, output reg fb_ack,
  output reg hs, output reg vs, output reg de, output reg [3:0] red, output reg [3:0] green, output reg [3:0] blue);
  reg [9:0] x, y;
  reg [2:0] rq;
  wire wr = rq[2] ^ rq[1];
  wire in_y = y >= 112 && y < 368;
  wire in_g = in_y && x >= 48 && x < 304;                // gray window
  wire in_c = in_y && x >= 336 && x < 592;               // colour window
  wire [9:0] xr = in_c ? x - 10'd336 : x - 10'd48;
  wire [9:0] yr = y - 10'd112;
  wire [13:0] raddr = {yr[7:1], xr[7:1]};
  wire [15:0] dg, dc;
`ifdef SIM
  reg [15:0] mg [0:16383]; reg [15:0] mc [0:16383]; reg [15:0] qg, qc;
  always @(posedge pix_clk) begin
    qg <= mg[wr ? fb_addr : raddr]; qc <= mc[wr ? fb_addr : raddr];
    if (wr && !fb_sel) mg[fb_addr] <= {4'd0, fb_data}; if (wr && fb_sel) mc[fb_addr] <= {4'd0, fb_data};
  end
  assign dg = qg; assign dc = qc;
`else
  SB_SPRAM256KA fbg(.ADDRESS(wr ? fb_addr : raddr), .DATAIN({4'd0, fb_data}), .MASKWREN(4'b1111), .WREN(wr && !fb_sel), .CHIPSELECT(1'b1),
    .CLOCK(pix_clk), .STANDBY(1'b0), .SLEEP(1'b0), .POWEROFF(1'b1), .DATAOUT(dg));
  SB_SPRAM256KA fbc(.ADDRESS(wr ? fb_addr : raddr), .DATAIN({4'd0, fb_data}), .MASKWREN(4'b1111), .WREN(wr && fb_sel), .CHIPSELECT(1'b1),
    .CLOCK(pix_clk), .STANDBY(1'b0), .SLEEP(1'b0), .POWEROFF(1'b1), .DATAOUT(dc));
`endif
  reg g1, c1, de1, hs1, vs1, wr1; reg [3:0] th1; reg [7:0] lastg; reg [11:0] lastc;
  function [3:0] bayer(input [1:0] by, input [1:0] bx);
    case ({by, bx})
      4'd0: bayer = 0;  4'd1: bayer = 8;  4'd2: bayer = 2;  4'd3: bayer = 10;
      4'd4: bayer = 12; 4'd5: bayer = 4;  4'd6: bayer = 14; 4'd7: bayer = 6;
      4'd8: bayer = 3;  4'd9: bayer = 11; 4'd10: bayer = 1; 4'd11: bayer = 9;
      4'd12: bayer = 15; 4'd13: bayer = 7; 4'd14: bayer = 13; default: bayer = 5;
    endcase
  endfunction
  wire [7:0] pg = wr1 ? lastg : dg[7:0];
  wire [11:0] pc = wr1 ? lastc : dc[11:0];
  wire [8:0] sum = {1'b0, pg} + {5'd0, th1};
  wire [3:0] g4 = sum[8] ? 4'd15 : sum[7:4];
  always @(posedge pix_clk) begin
    rq <= {rq[1:0], fb_req};
    if (wr) fb_ack <= rq[1];
    if (pix_reset) begin
      x <= 0; y <= 0; hs <= 1; vs <= 1; de <= 0; red <= 0; green <= 0; blue <= 0;
      g1 <= 0; c1 <= 0; de1 <= 0; hs1 <= 1; vs1 <= 1; wr1 <= 0; lastg <= 0; lastc <= 0; fb_ack <= 0; rq <= 0;
    end else begin
      if (x == 799) begin x <= 0; if (y == 524) y <= 0; else y <= y + 10'd1; end else x <= x + 10'd1;
      // stage 1: aligned with the SPRAM read data
      g1 <= in_g; c1 <= in_c; de1 <= x < 640 && y < 480; hs1 <= !(x >= 656 && x < 752); vs1 <= !(y >= 490 && y < 492);
      th1 <= bayer(y[1:0], x[1:0]); wr1 <= wr;
      // stage 2: pixel out
      if (g1) lastg <= pg;
      if (c1) lastc <= pc;
      hs <= hs1; vs <= vs1; de <= de1;
      if (!de1) begin red <= 0; green <= 0; blue <= 0; end
      else if (g1) begin red <= g4; green <= g4; blue <= g4; end
      else if (c1) begin red <= pc[11:8]; green <= pc[7:4]; blue <= pc[3:0]; end
      else begin red <= 4'd0; green <= 4'd1; blue <= 4'd3; end
    end
  end
endmodule
