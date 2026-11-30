`timescale 1ns/1ps
// Writes pixels through the CPU side handshake, captures one full frame, and checks geometry and levels.
module tb_video;
  reg clk = 0, rst = 1; always #20 clk = ~clk;
  reg req = 0; reg [13:0] addr = 0; reg [7:0] data = 0; wire ack, hs, vs, de; wire [3:0] r, g, b;
  video dut(.pix_clk(clk), .pix_reset(rst), .fb_req(req), .fb_addr(addr), .fb_data(data), .fb_ack(ack), .hs(hs), .vs(vs), .de(de), .red(r), .green(g), .blue(b));
  reg [11:0] cap [0:307199];
  integer i, errors = 0, n = 0, frames = 0, capturing = 0, xx, yy, hs_len = 0, lines = 0;
  reg vs_d = 1, hs_d = 1;
  task wr(input [13:0] a, input [7:0] d); begin addr = a; data = d; req = ~req; wait (ack == req); @(posedge clk); end endtask
  always @(posedge clk) begin
    vs_d <= vs; hs_d <= hs;
    if (!vs && vs_d && !capturing) begin n <= 0; lines <= 0; end
    if (capturing && de && n < 307200) begin cap[n] <= {r, g, b}; n <= n + 1; end
    if (capturing && !hs && hs_d) lines <= lines + 1;
  end
  function [11:0] at(input integer x, input integer y); at = cap[y * 640 + x]; endfunction
  initial begin
    #200 rst = 0;
    for (i = 0; i < 16384; i = i + 1) wr(i[13:0], 8'd100);
    wr(14'd7 * 128 + 5, 8'd255); wr(14'd127 * 128 + 127, 8'd0); wr(14'd0, 8'd255);
    @(negedge vs); @(posedge clk); capturing = 1;
    @(negedge vs); @(posedge clk); capturing = 0;
    if (n != 307200) begin errors = errors + 1; $display("active pixels %0d", n); end
    if (lines != 525) begin errors = errors + 1; $display("hsync pulses per frame %0d", lines); end
    for (yy = 0; yy < 480; yy = yy + 1) for (xx = 0; xx < 640; xx = xx + 1) begin : chk
      reg [11:0] p; integer fx, fy, inimg;
      p = at(xx, yy); inimg = xx >= 128 && xx < 512 && yy >= 48 && yy < 432; fx = (xx - 128) / 3; fy = (yy - 48) / 3;
      if (!inimg) begin if (p !== 12'h013) errors = errors + 1; end
      else if (fx == 5 && fy == 7) begin if (p !== 12'hfff) errors = errors + 1; end
      else if (fx == 0 && fy == 0) begin if (p !== 12'hfff) errors = errors + 1; end
      else if (fx == 127 && fy == 127) begin if (p !== 12'h000) errors = errors + 1; end
      else if (p !== 12'h666 && p !== 12'h777) errors = errors + 1;
    end
    $display("video frame check: active pixels %0d, hsync per frame %0d, pixel errors %0d", n, lines, errors);
    $finish;
  end
endmodule
