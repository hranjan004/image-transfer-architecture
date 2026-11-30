// 640x480 DVI output of a 128x128 8 bit grayscale framebuffer, shown three times enlarged in the centre.
// The framebuffer is one SPRAM block in the pixel clock domain. CPU writes arrive through a toggle
// handshake and steal a single pixel cycle. The 12 bit Pmod has four bits per colour, so the eight bit
// samples are ordered-dithered (4x4 Bayer) down to four.
module video(input pix_clk, input pix_reset,
  input fb_req, input [13:0] fb_addr, input [7:0] fb_data, output reg fb_ack,
  output reg hs, output reg vs, output reg de, output reg [3:0] red, output reg [3:0] green, output reg [3:0] blue);
  reg [9:0] x, y; reg [6:0] px, py; reg [1:0] cx, cy;
  reg [2:0] rq;
  wire wr = rq[2] ^ rq[1];
  wire [15:0] dout;
  wire in_img = x >= 128 && x < 512 && y >= 48 && y < 432;
`ifdef SIM
  reg [15:0] m [0:16383]; reg [15:0] q;
  always @(posedge pix_clk) begin q <= m[wr ? fb_addr : {py, px}]; if (wr) m[fb_addr] <= {8'd0, fb_data}; end
  assign dout = q;
`else
  SB_SPRAM256KA fb(.ADDRESS(wr ? fb_addr : {py, px}), .DATAIN({8'd0, fb_data}), .MASKWREN(4'b1111), .WREN(wr), .CHIPSELECT(1'b1),
    .CLOCK(pix_clk), .STANDBY(1'b0), .SLEEP(1'b0), .POWEROFF(1'b1), .DATAOUT(dout));
`endif
  reg in1, de1, hs1, vs1, wr1; reg [3:0] th1; reg [7:0] last;
  function [3:0] bayer(input [1:0] by, input [1:0] bx);
    case ({by, bx})
      4'd0: bayer = 0;  4'd1: bayer = 8;  4'd2: bayer = 2;  4'd3: bayer = 10;
      4'd4: bayer = 12; 4'd5: bayer = 4;  4'd6: bayer = 14; 4'd7: bayer = 6;
      4'd8: bayer = 3;  4'd9: bayer = 11; 4'd10: bayer = 1; 4'd11: bayer = 9;
      4'd12: bayer = 15; 4'd13: bayer = 7; 4'd14: bayer = 13; default: bayer = 5;
    endcase
  endfunction
  wire [7:0] pix = wr1 ? last : dout[7:0];
  wire [8:0] sum = {1'b0, pix} + {5'd0, th1};
  wire [3:0] g4 = sum[8] ? 4'd15 : sum[7:4];
  always @(posedge pix_clk) begin
    rq <= {rq[1:0], fb_req};
    if (wr) fb_ack <= rq[1];
    if (pix_reset) begin
      x <= 0; y <= 0; px <= 0; py <= 0; cx <= 0; cy <= 0; hs <= 1; vs <= 1; de <= 0; red <= 0; green <= 0; blue <= 0;
      in1 <= 0; de1 <= 0; hs1 <= 1; vs1 <= 1; wr1 <= 0; last <= 0; fb_ack <= 0; rq <= 0;
    end else begin
      if (x == 799) begin
        x <= 0;
        if (y == 524) y <= 0; else y <= y + 10'd1;
        if (y == 47) begin py <= 0; cy <= 0; end
        else if (y >= 48 && y < 432) begin if (cy == 2) begin cy <= 0; py <= py + 7'd1; end else cy <= cy + 2'd1; end
      end else x <= x + 10'd1;
      if (x == 127) begin px <= 0; cx <= 0; end
      else if (x >= 128 && x < 512) begin if (cx == 2) begin cx <= 0; px <= px + 7'd1; end else cx <= cx + 2'd1; end
      // stage 1: aligned with the SPRAM read data
      in1 <= in_img; de1 <= x < 640 && y < 480; hs1 <= !(x >= 656 && x < 752); vs1 <= !(y >= 490 && y < 492);
      th1 <= bayer(y[1:0], x[1:0]); wr1 <= wr;
      // stage 2: pixel out
      if (in1) last <= pix;
      hs <= hs1; vs <= vs1; de <= de1;
      if (!de1) begin red <= 0; green <= 0; blue <= 0; end
      else if (in1) begin red <= g4; green <= g4; blue <= g4; end
      else begin red <= 4'd0; green <= 4'd1; blue <= 4'd3; end
    end
  end
endmodule
