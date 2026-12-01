// HSV edge stage. Scans the 128x128 decoded image held in external RAM, computes the 3x3 Sobel gradients
// with edge replication, and writes one 12 bit RGB pixel per position:
//   hue   = direction of the gradient, atan2(Gy, Gx), approximated per octant in 96 steps of 3.75 degrees
//   value = sigmoid of the magnitude |Gx| + |Gy| (64 entry table), a soft threshold
//   saturation is full
// No multiplier blocks and no block RAM. host/edge_model.py is the bit exact reference.
module edge_hsv(input clk, input resetn, input start, output busy,
  output rd_en, output [13:0] rd_addr, input [31:0] rd_data,
  output wr_valid, output [13:0] wr_addr, output [11:0] wr_rgb, input wr_ready,
  output reg [31:0] checksum);
  localparam IDLE = 3'd0, ADDR = 3'd1, DATA = 3'd2, POLAR = 3'd3, COLOUR = 3'd4, WRITE = 3'd5;
  reg [2:0] st; reg [6:0] h96; reg [3:0] sig; reg [11:0] rgb;   // two register stages keep the arithmetic off the critical path
  reg [6:0] ex, ey; reg [1:0] kx, ky, lane; reg signed [11:0] gx, gy;
  wire [6:0] nx = kx == 2'd0 ? (ex == 7'd0 ? 7'd0 : ex - 7'd1) : kx == 2'd2 ? (ex == 7'd127 ? 7'd127 : ex + 7'd1) : ex;
  wire [6:0] ny = ky == 2'd0 ? (ey == 7'd0 ? 7'd0 : ey - 7'd1) : ky == 2'd2 ? (ey == 7'd127 ? 7'd127 : ey + 7'd1) : ey;
  assign busy = st != IDLE;
  assign rd_en = st == ADDR;
  assign rd_addr = {2'b01, ny, nx[6:2]};                 // image copy lives at byte offset 0x4000
  wire [7:0] p = lane == 2'd0 ? rd_data[7:0] : lane == 2'd1 ? rd_data[15:8] : lane == 2'd2 ? rd_data[23:16] : rd_data[31:24];
  wire signed [11:0] p1 = {4'd0, p};
  wire signed [11:0] p2 = {3'd0, p, 1'b0};

  // ---- direction: octant arctangent ----
  wire [11:0] axw = gx[11] ? (~gx + 12'd1) : gx;
  wire [11:0] ayw = gy[11] ? (~gy + 12'd1) : gy;
  wire [10:0] ax = axw[10:0], ay = ayw[10:0];
  wire xbig = ax >= ay;
  wire [10:0] mx = xbig ? ax : ay, mn = xbig ? ay : ax;
  wire [13:0] mn8 = {mn, 3'b000};
  wire [13:0] m1 = {3'd0, mx}, m2 = {2'd0, mx, 1'b0}, m4 = {1'b0, mx, 2'b00};
  wire [13:0] m3 = m1 + m2, m5 = m4 + m1, m6 = m4 + m2, m7 = m4 + m3;
  wire [2:0] kcnt = {2'd0, mn8 >= m1} + {2'd0, mn8 >= m2} + {2'd0, mn8 >= m3} + {2'd0, mn8 >= m4} + {2'd0, mn8 >= m5} + {2'd0, mn8 >= m6} + {2'd0, mn8 >= m7};
  reg [6:0] base;
  always @* case (kcnt)
    3'd0: base = 7'd1;  3'd1: base = 7'd3;  3'd2: base = 7'd5;  3'd3: base = 7'd6;
    3'd4: base = 7'd8;  3'd5: base = 7'd9;  3'd6: base = 7'd10; default: base = 7'd12;
  endcase
  wire [6:0] th0 = xbig ? base : 7'd24 - base;
  wire [6:0] th1 = gx[11] ? 7'd48 - th0 : th0;
  wire [6:0] h96_c = gy[11] ? (th1 == 7'd0 ? 7'd0 : 7'd96 - th1) : th1;

  // ---- strength: sigmoid of the magnitude ----
  wire [11:0] mag = {1'b0, ax} + {1'b0, ay};
  reg [3:0] sig_c;
  always @* case (mag[10:5])
      6'd0: sig_c = 4'd0;
      6'd1: sig_c = 4'd1;
      6'd2: sig_c = 4'd1;
      6'd3: sig_c = 4'd3;
      6'd4: sig_c = 4'd5;
      6'd5: sig_c = 4'd8;
      6'd6: sig_c = 4'd10;
      6'd7: sig_c = 4'd12;
      6'd8: sig_c = 4'd14;
      6'd9: sig_c = 4'd14;
      6'd10: sig_c = 4'd15;
      6'd11: sig_c = 4'd15;
      6'd12: sig_c = 4'd15;
      6'd13: sig_c = 4'd15;
      6'd14: sig_c = 4'd15;
      6'd15: sig_c = 4'd15;
      6'd16: sig_c = 4'd15;
      6'd17: sig_c = 4'd15;
      6'd18: sig_c = 4'd15;
      6'd19: sig_c = 4'd15;
      6'd20: sig_c = 4'd15;
      6'd21: sig_c = 4'd15;
      6'd22: sig_c = 4'd15;
      6'd23: sig_c = 4'd15;
      6'd24: sig_c = 4'd15;
      6'd25: sig_c = 4'd15;
      6'd26: sig_c = 4'd15;
      6'd27: sig_c = 4'd15;
      6'd28: sig_c = 4'd15;
      6'd29: sig_c = 4'd15;
      6'd30: sig_c = 4'd15;
      6'd31: sig_c = 4'd15;
      6'd32: sig_c = 4'd15;
      6'd33: sig_c = 4'd15;
      6'd34: sig_c = 4'd15;
      6'd35: sig_c = 4'd15;
      6'd36: sig_c = 4'd15;
      6'd37: sig_c = 4'd15;
      6'd38: sig_c = 4'd15;
      6'd39: sig_c = 4'd15;
      6'd40: sig_c = 4'd15;
      6'd41: sig_c = 4'd15;
      6'd42: sig_c = 4'd15;
      6'd43: sig_c = 4'd15;
      6'd44: sig_c = 4'd15;
      6'd45: sig_c = 4'd15;
      6'd46: sig_c = 4'd15;
      6'd47: sig_c = 4'd15;
      6'd48: sig_c = 4'd15;
      6'd49: sig_c = 4'd15;
      6'd50: sig_c = 4'd15;
      6'd51: sig_c = 4'd15;
      6'd52: sig_c = 4'd15;
      6'd53: sig_c = 4'd15;
      6'd54: sig_c = 4'd15;
      6'd55: sig_c = 4'd15;
      6'd56: sig_c = 4'd15;
      6'd57: sig_c = 4'd15;
      6'd58: sig_c = 4'd15;
      6'd59: sig_c = 4'd15;
      6'd60: sig_c = 4'd15;
      6'd61: sig_c = 4'd15;
      6'd62: sig_c = 4'd15;
      6'd63: sig_c = 4'd15;
    default: sig_c = 4'd15;
  endcase

  // ---- HSV to RGB, full saturation ----
  wire [2:0] sec = h96[6:4]; wire [3:0] f = h96[3:0];
  wire [8:0] qw = sig * (5'd16 - {1'b0, f}); wire [7:0] tw = sig * f;
  wire [3:0] q = qw[7:4], t = tw[7:4], v = sig;
  reg [11:0] rgb_c;
  always @* case (sec)
    3'd0: rgb_c = {v, t, 4'd0};
    3'd1: rgb_c = {q, v, 4'd0};
    3'd2: rgb_c = {4'd0, v, t};
    3'd3: rgb_c = {4'd0, q, v};
    3'd4: rgb_c = {t, 4'd0, v};
    default: rgb_c = {v, 4'd0, q};
  endcase
  assign wr_valid = st == WRITE;
  assign wr_addr = {ey, ex};
  assign wr_rgb = rgb;

  always @(posedge clk) begin
    if (!resetn) begin h96 <= 0; sig <= 0; rgb <= 0; st <= IDLE; ex <= 0; ey <= 0; kx <= 0; ky <= 0; gx <= 0; gy <= 0; lane <= 0; checksum <= 0; end
    else case (st)
      IDLE: if (start) begin ex <= 0; ey <= 0; kx <= 0; ky <= 0; gx <= 0; gy <= 0; checksum <= 0; st <= ADDR; end
      ADDR: begin lane <= nx[1:0]; st <= DATA; end
      DATA: begin
        if (kx == 2'd0) gx <= gx - (ky == 2'd1 ? p2 : p1);
        if (kx == 2'd2) gx <= gx + (ky == 2'd1 ? p2 : p1);
        if (ky == 2'd0) gy <= gy - (kx == 2'd1 ? p2 : p1);
        if (ky == 2'd2) gy <= gy + (kx == 2'd1 ? p2 : p1);
        if (kx == 2'd2 && ky == 2'd2) st <= POLAR;
        else begin st <= ADDR; if (kx == 2'd2) begin kx <= 0; ky <= ky + 2'd1; end else kx <= kx + 2'd1; end
      end
      POLAR: begin h96 <= h96_c; sig <= sig_c; st <= COLOUR; end
      COLOUR: begin rgb <= rgb_c; st <= WRITE; end
      WRITE: if (wr_ready) begin
        checksum <= {checksum[30:0], checksum[31]} ^ {20'd0, rgb};
        gx <= 0; gy <= 0; kx <= 0; ky <= 0;
        if (ex == 7'd127) begin ex <= 0; ey <= ey + 7'd1; st <= ey == 7'd127 ? IDLE : ADDR; end
        else begin ex <= ex + 7'd1; st <= ADDR; end
      end
      default: st <= IDLE;
    endcase
  end
endmodule
