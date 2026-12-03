// HSV edge stage. Works on the 128x128 decoded image held in external RAM and produces, for every pixel,
//   H = 179 * (atan2(Gy, Gx) + pi) / (2 * pi)      edge direction, 0 .. 179
//   V = 255 * sigmoid(8 * (mag / max - 0.5))       edge strength, 0 .. 255, relative to the strongest edge
//   S = 255
// Gx, Gy: 3x3 Sobel, border pixels replicated.
// mag:    Gx^2 + Gy^2 selects a row of a square root table (step 64 below 65536, step 2048 above).
// H:      |Gx| and |Gy| are shifted together until the larger is 32 .. 63. {hi[4:0], lo[5:0]} reads
//         atan(lo / hi) in 1/8 hue units from a table. The swap and the two signs place the octant.
// V:      idx = min(mag * gain / 4096, 511) reads the sigmoid table, gain = round(4096 * 511 / max).
// A full run makes two passes: the first finds max, the second writes each pixel to the colour framebuffer as
// 12 bit RGB and folds {H, V} into a checksum. A tile run writes the H and V bytes of one 16x16 tile to a
// scratch area so the firmware can serve them over HTTP. The three tables sit in the same external RAM.
// host/edge_model.py is the bit exact reference.
module edge_hsv(input clk, input resetn,
  input start, input start_tile, input [5:0] tile, output busy,
  output ram_en, output reg [13:0] ram_addr, input [31:0] ram_rdata, output [3:0] ram_wstrb, output [31:0] ram_wdata,
  output wr_valid, output [13:0] wr_addr, output [11:0] wr_rgb, input wr_ready,
  output reg [31:0] checksum, output reg [10:0] gmax, output reg [15:0] gain);
  localparam IDLE = 5'd0, P_ADDR = 5'd1, P_DATA = 5'd2, SUM = 5'd3, M_ADDR = 5'd4, M_DATA = 5'd5, DIV = 5'd6, G_MUL = 5'd7,
             V_ADDR = 5'd8, V_DATA = 5'd9, H_ADDR = 5'd10, H_DATA = 5'd11, H_FIN = 5'd12, C1 = 5'd13, C2 = 5'd14, WRITE = 5'd15,
             T_H = 5'd16, T_V = 5'd17;
  reg [4:0] st; reg pass, tmode; reg [6:0] ex, ey; reg [1:0] kx, ky, lane; reg signed [11:0] gx, gy;
  reg [21:0] sum; reg [10:0] magr; reg [8:0] vidx; reg [10:0] hidx; reg swap, sx, sy; reg [7:0] v, tq, h;
  reg [12:0] qx, tx; reg [3:0] q4, t4; reg [21:0] dnum, dquo; reg [11:0] drem; reg [4:0] dcnt;
  assign busy = st != IDLE;

  // ---- pixel fetch ----
  wire [6:0] nx = kx == 2'd0 ? (ex == 7'd0 ? 7'd0 : ex - 7'd1) : kx == 2'd2 ? (ex == 7'd127 ? 7'd127 : ex + 7'd1) : ex;
  wire [6:0] ny = ky == 2'd0 ? (ey == 7'd0 ? 7'd0 : ey - 7'd1) : ky == 2'd2 ? (ey == 7'd127 ? 7'd127 : ey + 7'd1) : ey;
  wire [7:0] rbyte = lane == 2'd0 ? ram_rdata[7:0] : lane == 2'd1 ? ram_rdata[15:8] : lane == 2'd2 ? ram_rdata[23:16] : ram_rdata[31:24];
  wire signed [11:0] p1 = {4'd0, rbyte};
  wire signed [11:0] p2 = {3'd0, rbyte, 1'b0};

  // ---- magnitude: row of the square root table ----
  wire signed [23:0] gxsq = gx * gx;
  wire signed [23:0] gysq = gy * gy;
  wire fine = sum[21:16] == 6'd0;
  wire [10:0] row = fine ? {1'b0, sum[15:6]} : {1'b1, sum[21] ? 10'd1023 : sum[20:11]};
  wire [10:0] root = lane[0] ? ram_rdata[26:16] : ram_rdata[10:0];

  // ---- value: index of the sigmoid table ----
  wire [26:0] scaled = magr * gain;
  wire [8:0] vidx_c = (|scaled[26:21]) ? 9'd511 : scaled[20:12];

  // ---- hue: normalise, then index of the octant table ----
  wire [11:0] axw = gx[11] ? (~gx + 12'd1) : gx;
  wire [11:0] ayw = gy[11] ? (~gy + 12'd1) : gy;
  wire [9:0] ax = axw[9:0], ay = ayw[9:0];
  wire [9:0] big = ax | ay;
  reg [3:0] msb; integer i;
  always @* begin msb = 4'd0; for (i = 0; i < 10; i = i + 1) if (big[i]) msb = i[3:0]; end
  wire swap_c = ay > ax;
  wire [9:0] hi_full = swap_c ? ay : ax, lo_full = swap_c ? ax : ay;
  wire right = msb >= 4'd5;
  wire [3:0] rsh = msb - 4'd5, lsh = 4'd5 - msb;
  wire [9:0] hs = right ? (hi_full >> rsh) : (hi_full << lsh);
  wire [9:0] ls = right ? (lo_full >> rsh) : (lo_full << lsh);
  wire [10:0] hidx_c = {hs[4:0], ls[5:0]};
  // undo the swap (0 .. 358), place the quadrant, round to whole hue units
  wire [10:0] tw = {3'd0, tq};
  wire [10:0] aw = swap ? 11'd358 - tw : tw;
  wire [10:0] hue8 = sx ? (sy ? aw : 11'd1432 - aw) : (sy ? 11'd716 - aw : 11'd716 + aw);
  wire [10:0] hue8r = hue8 + 11'd4;

  // ---- HSV to 12 bit RGB for the display, six sectors of 30 hue units ----
  wire [2:0] sec = h < 8'd30 ? 3'd0 : h < 8'd60 ? 3'd1 : h < 8'd90 ? 3'd2 : h < 8'd120 ? 3'd3 : h < 8'd150 ? 3'd4 : 3'd5;
  wire [7:0] secbase = sec == 3'd0 ? 8'd0 : sec == 3'd1 ? 8'd30 : sec == 3'd2 ? 8'd60 : sec == 3'd3 ? 8'd90 : sec == 3'd4 ? 8'd120 : 8'd150;
  wire [7:0] fw = h - secbase;
  wire [4:0] f = fw[4:0];
  wire [4:0] fi = 5'd30 - f;
  wire [26:0] qd = qx * 14'd8739;                           // x / 30 = (x * 8739) >> 18, exact for x up to 7650
  wire [26:0] td = tx * 14'd8739;
  wire [3:0] v4 = v[7:4];
  reg [11:0] rgb;
  always @* case (sec)
    3'd0: rgb = {v4, t4, 4'd0};
    3'd1: rgb = {q4, v4, 4'd0};
    3'd2: rgb = {4'd0, v4, t4};
    3'd3: rgb = {4'd0, q4, v4};
    3'd4: rgb = {t4, 4'd0, v4};
    default: rgb = {v4, 4'd0, q4};
  endcase
  assign wr_valid = st == WRITE;
  assign wr_addr = {ey, ex};
  assign wr_rgb = rgb;

  // ---- external RAM port ----
  wire [7:0] ti = {ey[3:0], ex[3:0]};
  assign ram_en = st == P_ADDR || st == M_ADDR || st == V_ADDR || st == H_ADDR || st == T_H || st == T_V;
  always @* case (st)
    M_ADDR: ram_addr = {4'b1000, row[10:1]};                // square root table at byte 0x8000, 16 bit entries
    H_ADDR: ram_addr = {5'b10010, hidx[10:2]};              // hue table at 0x9000
    V_ADDR: ram_addr = {7'b1001100, vidx[8:2]};             // value table at 0x9800
    T_H:    ram_addr = {8'b10100000, ti[7:2]};              // tile scratch at 0xA000: 256 H bytes, then 256 V bytes
    T_V:    ram_addr = {8'b10100001, ti[7:2]};
    default: ram_addr = {2'b01, ny, nx[6:2]};               // decoded image at 0x4000
  endcase
  wire twrite = st == T_H || st == T_V;
  assign ram_wstrb = twrite ? (4'b0001 << ex[1:0]) : 4'd0;
  assign ram_wdata = st == T_H ? {4{h}} : {4{v}};

  // ---- gain = round(4096 * 511 / max), one restoring division per image ----
  wire [12:0] dsh = {drem, dnum[21]};
  wire dge = dsh >= {2'd0, gmax};
  wire [12:0] dsub = dsh - {2'd0, gmax};

  wire lastx = tmode ? ex[3:0] == 4'd15 : ex == 7'd127;
  wire lasty = tmode ? ey[3:0] == 4'd15 : ey == 7'd127;
  wire [6:0] firstx = tmode ? {ex[6:4], 4'd0} : 7'd0;
  task next_pixel; begin
    gx <= 0; gy <= 0; kx <= 0; ky <= 0;
    if (!lastx) begin ex <= ex + 7'd1; st <= P_ADDR; end
    else begin
      ex <= firstx;
      if (!lasty) begin ey <= ey + 7'd1; st <= P_ADDR; end
      else if (!pass) begin ey <= 0; dnum <= 22'd2093056 + {12'd0, gmax[10:1]}; dquo <= 0; drem <= 0; dcnt <= 0; st <= DIV; end
      else st <= IDLE;
    end
  end endtask

  always @(posedge clk) begin
    if (!resetn) begin
      st <= IDLE; pass <= 0; tmode <= 0; ex <= 0; ey <= 0; kx <= 0; ky <= 0; lane <= 0; gx <= 0; gy <= 0; sum <= 0; magr <= 0; vidx <= 0; hidx <= 0;
      swap <= 0; sx <= 0; sy <= 0; v <= 0; tq <= 0; h <= 0; qx <= 0; tx <= 0; q4 <= 0; t4 <= 0; dnum <= 0; dquo <= 0; drem <= 0; dcnt <= 0;
      checksum <= 0; gmax <= 0; gain <= 16'd4096;
    end else case (st)
      IDLE: begin
        gx <= 0; gy <= 0; kx <= 0; ky <= 0;
        if (start) begin ex <= 0; ey <= 0; pass <= 0; tmode <= 0; gmax <= 0; checksum <= 0; st <= P_ADDR; end
        else if (start_tile) begin ex <= {tile[2:0], 4'd0}; ey <= {tile[5:3], 4'd0}; pass <= 1; tmode <= 1; st <= P_ADDR; end
      end
      P_ADDR: begin lane <= nx[1:0]; st <= P_DATA; end
      P_DATA: begin
        if (kx == 2'd0) gx <= gx - (ky == 2'd1 ? p2 : p1);
        if (kx == 2'd2) gx <= gx + (ky == 2'd1 ? p2 : p1);
        if (ky == 2'd0) gy <= gy - (kx == 2'd1 ? p2 : p1);
        if (ky == 2'd2) gy <= gy + (kx == 2'd1 ? p2 : p1);
        if (kx == 2'd2 && ky == 2'd2) st <= SUM;
        else begin st <= P_ADDR; if (kx == 2'd2) begin kx <= 0; ky <= ky + 2'd1; end else kx <= kx + 2'd1; end
      end
      SUM: begin sum <= gxsq[21:0] + gysq[21:0]; st <= M_ADDR; end
      M_ADDR: begin lane <= {1'b0, row[0]}; st <= M_DATA; end
      M_DATA: begin
        magr <= root;
        if (pass) st <= G_MUL;
        else begin if (root > gmax) gmax <= root; next_pixel; end
      end
      DIV: begin
        dnum <= {dnum[20:0], 1'b0}; drem <= dge ? dsub[11:0] : dsh[11:0]; dquo <= {dquo[20:0], dge}; dcnt <= dcnt + 5'd1;
        if (dcnt == 5'd22) begin
          gain <= (gmax == 11'd0 || |dquo[21:16]) ? 16'hffff : dquo[15:0] == 16'd0 ? 16'd1 : dquo[15:0];
          pass <= 1; st <= P_ADDR;
        end
      end
      G_MUL: begin vidx <= vidx_c; hidx <= hidx_c; swap <= swap_c; sx <= gx[11]; sy <= gy[11]; st <= V_ADDR; end
      V_ADDR: begin lane <= vidx[1:0]; st <= V_DATA; end
      V_DATA: begin v <= rbyte; st <= H_ADDR; end
      H_ADDR: begin lane <= hidx[1:0]; st <= H_DATA; end
      H_DATA: begin tq <= rbyte; st <= H_FIN; end
      H_FIN: begin h <= hue8r[10:3]; st <= tmode ? T_H : C1; end
      C1: begin qx <= v * fi; tx <= v * f; st <= C2; end
      C2: begin q4 <= qd[25:22]; t4 <= td[25:22]; st <= WRITE; end
      WRITE: if (wr_ready) begin checksum <= {checksum[30:0], checksum[31]} ^ {16'd0, h, v}; next_pixel; end
      T_H: st <= T_V;
      T_V: next_pixel;
      default: st <= IDLE;
    endcase
  end
endmodule
