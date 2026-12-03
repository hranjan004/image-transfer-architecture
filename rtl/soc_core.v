// Shared SoC for both boards: PicoRV32 (RV32IC, barrel shifter, no multiplier), block RAM preloaded with
// the firmware, UART with a 512 byte receive FIFO, hardware CRC-32, microsecond timer, system info.
// The only per-board differences are parameters and the optional external RAM / framebuffer port.
//   0x0000_0000  RAM (RAM_WORDS words of block RAM, firmware image)
//   0x0200_0000  IO registers (see below)
//   0x4000_0000  64 KiB SPRAM (USE_SPRAM=1 only, iCE40 UP5K)
module soc_core #(
  parameter RAM_WORDS = 3072,
  parameter FIRMWARE = "build/fw.hex",
  parameter EXT_INIT = "",            // simulation only: preload of the external RAM
  parameter BOARD_ID = 1,
  parameter CLK_HZ = 25000000,
  parameter UART_DIV = 25,            // clocks per bit (1 Mbaud)
  parameter US_DIV = 25,              // clocks per microsecond
  parameter USE_SPRAM = 0
)(
  input clk, input resetn, output trap,
  input uart_rx, output uart_tx,
  output reg [7:0] led,
  output reg fb_req, output reg [13:0] fb_addr, output reg [11:0] fb_data, output reg fb_sel, input fb_ack,
  output reg spi_sck, output reg spi_cs_n, output reg spi_mosi, input spi_miso      // SPI flash master (mode 0, SCK = clk/2)
);
  wire mem_valid, mem_instr;
  wire [31:0] mem_addr, mem_wdata;
  wire [3:0] mem_wstrb;
  reg mem_ready;
  wire [31:0] mem_rdata;
  picorv32 #(
    .ENABLE_COUNTERS(0), .ENABLE_COUNTERS64(0), .ENABLE_REGS_DUALPORT(1), .BARREL_SHIFTER(1),
    .COMPRESSED_ISA(1), .CATCH_MISALIGN(0), .CATCH_ILLINSN(1), .ENABLE_MUL(0), .ENABLE_FAST_MUL(0),
    .ENABLE_DIV(0), .ENABLE_IRQ(0), .PROGADDR_RESET(32'h0), .STACKADDR(4*RAM_WORDS)
  ) cpu (
    .clk(clk), .resetn(resetn), .trap(trap),
    .mem_valid(mem_valid), .mem_instr(mem_instr), .mem_ready(mem_ready),
    .mem_addr(mem_addr), .mem_wdata(mem_wdata), .mem_wstrb(mem_wstrb), .mem_rdata(mem_rdata),
    .irq(32'd0), .pcpi_wr(1'b0), .pcpi_rd(32'd0), .pcpi_wait(1'b0), .pcpi_ready(1'b0)
  );
  wire strobe = mem_valid && !mem_ready;
  wire sel_ram = mem_addr[31:16] == 16'h0000;
  wire sel_io  = mem_addr[31:24] == 8'h02;
  wire sel_ext = (USE_SPRAM != 0) && mem_addr[31:28] == 4'h4;

  // ---- main RAM: read data is never used on a write cycle, so no collision logic is needed ----
  (* no_rw_check *) reg [31:0] ram [0:RAM_WORDS-1];
  initial $readmemh(FIRMWARE, ram);
  reg [31:0] ram_q;
  wire [11:0] ram_a = mem_addr[13:2];
  always @(posedge clk) if (strobe && sel_ram) begin
    ram_q <= ram[ram_a];
    if (mem_wstrb[0]) ram[ram_a][7:0]   <= mem_wdata[7:0];
    if (mem_wstrb[1]) ram[ram_a][15:8]  <= mem_wdata[15:8];
    if (mem_wstrb[2]) ram[ram_a][23:16] <= mem_wdata[23:16];
    if (mem_wstrb[3]) ram[ram_a][31:24] <= mem_wdata[31:24];
  end

  // ---- optional external RAM (image store on the iCEBreaker) ----
  wire [31:0] ext_q;
  reg edge_start, edge_tile_start; reg [5:0] edge_tile; wire edge_busy, edge_en, edge_wr_valid, edge_wr_ready; wire [13:0] edge_addr, edge_wr_addr; wire [11:0] edge_wr_rgb;
  wire [31:0] edge_sum, edge_wdata; wire [3:0] edge_wstrb; wire [10:0] edge_max; wire [15:0] edge_gain;
  generate if (USE_SPRAM) begin : ext
    // the HSV edge stage borrows the RAM port while it runs; the firmware waits for it
    spram16k32 #(.INIT(EXT_INIT)) ram_ext(.clk(clk), .en(edge_busy ? edge_en : strobe && sel_ext), .addr(edge_busy ? edge_addr : mem_addr[15:2]),
      .wdata(edge_busy ? edge_wdata : mem_wdata), .wstrb(edge_busy ? edge_wstrb : mem_wstrb), .rdata(ext_q));
    edge_hsv edges(.clk(clk), .resetn(resetn), .start(edge_start), .start_tile(edge_tile_start), .tile(edge_tile), .busy(edge_busy),
      .ram_en(edge_en), .ram_addr(edge_addr), .ram_rdata(ext_q), .ram_wstrb(edge_wstrb), .ram_wdata(edge_wdata),
      .wr_valid(edge_wr_valid), .wr_addr(edge_wr_addr), .wr_rgb(edge_wr_rgb), .wr_ready(edge_wr_ready), .checksum(edge_sum), .gmax(edge_max), .gain(edge_gain));
  end else begin : noext
    assign ext_q = 32'd0; assign edge_busy = 1'b0; assign edge_en = 1'b0; assign edge_addr = 14'd0; assign edge_wdata = 32'd0; assign edge_wstrb = 4'd0;
    assign edge_wr_valid = 1'b0; assign edge_wr_addr = 14'd0; assign edge_wr_rgb = 12'd0; assign edge_sum = 32'd0; assign edge_max = 11'd0; assign edge_gain = 16'd0;
  end endgenerate

  // ---- UART ----
  wire rx_valid; wire [7:0] rx_byte;
  reg tx_start; reg [7:0] tx_byte; wire tx_busy;
  uart_rx #(.DIV(UART_DIV)) urx(.clk(clk), .resetn(resetn), .rx(uart_rx), .valid(rx_valid), .data(rx_byte));
  uart_tx #(.DIV(UART_DIV)) utx(.clk(clk), .resetn(resetn), .tx(uart_tx), .start(tx_start), .data(tx_byte), .busy(tx_busy));
  // receive FIFO, 512 bytes in one block RAM; rx_dout always shows the byte at the read pointer
  reg [7:0] fifo [0:511];
  reg [8:0] wr_ptr, rd_ptr;
  reg [7:0] rx_dout; reg rx_avail; reg [7:0] overruns;
  wire [5:0] reg_i = mem_addr[7:2];
  wire io_wr = strobe && sel_io && mem_wstrb[0];
  wire io_rd = strobe && sel_io && mem_wstrb == 4'd0;
  wire rx_pop = io_rd && reg_i == 6'd0 && rx_avail;
  wire [8:0] rd_next = rd_ptr + {8'd0, rx_pop};
  wire fifo_full = (wr_ptr + 9'd1) == rd_ptr;
  always @(posedge clk) begin
    rx_dout <= fifo[rd_next];
    if (rx_valid && !fifo_full) fifo[wr_ptr] <= rx_byte;
    if (!resetn) begin wr_ptr <= 0; rd_ptr <= 0; rx_avail <= 0; overruns <= 0; end
    else begin
      rd_ptr <= rd_next;
      rx_avail <= wr_ptr != rd_next;
      if (rx_valid) begin if (fifo_full) overruns <= overruns + (overruns != 8'hff); else wr_ptr <= wr_ptr + 9'd1; end
    end
  end

  // ---- CRC-32 (IEEE, reflected), one byte per write ----
  reg [31:0] crc;
  function [31:0] crc_byte(input [31:0] c, input [7:0] d);
    integer i; reg [31:0] x;
    begin x = c ^ {24'd0, d}; for (i = 0; i < 8; i = i + 1) x = x[0] ? (x >> 1) ^ 32'hEDB88320 : (x >> 1); crc_byte = x; end
  endfunction

  // ---- microsecond timer ----
  reg [7:0] pre; reg [31:0] us;
  always @(posedge clk) begin
    if (!resetn) begin pre <= 0; us <= 0; end
    else if (pre == US_DIV - 1) begin pre <= 0; us <= us + 1; end
    else pre <= pre + 1;
  end

  // ---- SPI master: one byte per write to register 12, chip select in register 13 ----
  reg spi_busy; reg [7:0] spi_sh; reg [3:0] spi_cnt;
  wire spi_go = io_wr && reg_i == 6'd12 && !spi_busy;
  always @(posedge clk) begin
    if (!resetn) begin spi_busy <= 0; spi_sck <= 0; spi_mosi <= 0; spi_cs_n <= 1; spi_sh <= 0; spi_cnt <= 0; end
    else begin
      if (io_wr && reg_i == 6'd13) spi_cs_n <= mem_wdata[0];
      if (!spi_busy) begin
        if (spi_go) begin spi_sh <= mem_wdata[7:0]; spi_mosi <= mem_wdata[7]; spi_busy <= 1; spi_cnt <= 0; end
      end else begin
        spi_cnt <= spi_cnt + 4'd1;
        if (!spi_cnt[0]) begin spi_sck <= 1; spi_sh <= {spi_sh[6:0], spi_miso}; end          // rising edge: sample
        else begin spi_sck <= 0; spi_mosi <= spi_sh[7]; if (spi_cnt == 4'd15) spi_busy <= 0; end   // falling edge: shift
      end
    end
  end

  // ---- IO registers ----
  //  0 UART data   R {avail[8], byte} (pops)   W transmit byte
  //  1 UART status R {overruns[15:8], tx_ready[1], rx_avail[0]}
  //  2 timer, microseconds                  3 CRC: W byte, R result      4 CRC init (W)
  //  5 board id   6 RAM bytes   7 clock Hz  8 LEDs   9 framebuffer write {addr[21:8], pixel[7:0]}
  // 14 HSV edge stage: W bit 0 full run, bit 1 one tile (number in bits 13:8), R busy
  // 15 checksum of the last edge image    16 {gain, max magnitude} of the last full run
  // 10 external RAM bytes       11 framebuffer busy      12 SPI byte: W send, R {busy[8], received[7:0]}   13 SPI chip select (W)
  reg [1:0] fb_ack_s;
  wire fb_busy = fb_req ^ fb_ack_s[1];
  assign edge_wr_ready = edge_wr_valid && !fb_busy;
  reg [31:0] io_q;
  always @(posedge clk) begin
    tx_start <= 0; edge_start <= 0; edge_tile_start <= 0;
    fb_ack_s <= {fb_ack_s[0], fb_ack};
    if (!resetn) begin led <= 0; crc <= 32'hffffffff; fb_req <= 0; fb_addr <= 0; fb_data <= 0; fb_sel <= 0; tx_byte <= 0; end
    else begin
      if (io_wr) case (reg_i)
        6'd0: begin tx_byte <= mem_wdata[7:0]; tx_start <= 1; end
        6'd3: crc <= crc_byte(crc, mem_wdata[7:0]);
        6'd4: crc <= 32'hffffffff;
        6'd8: led <= mem_wdata[7:0];
        6'd9: begin fb_addr <= mem_wdata[21:8]; fb_data <= {4'd0, mem_wdata[7:0]}; fb_sel <= 0; fb_req <= ~fb_req; end
        6'd14: begin edge_start <= mem_wdata[0]; edge_tile_start <= mem_wdata[1]; edge_tile <= mem_wdata[13:8]; end
        default: ;
      endcase
      if (edge_wr_ready) begin fb_addr <= edge_wr_addr; fb_data <= edge_wr_rgb; fb_sel <= 1; fb_req <= ~fb_req; end   // colour pixel from the edge stage
    end
    if (io_rd) case (reg_i)
      6'd0: io_q <= {23'd0, rx_avail, rx_dout};
      6'd1: io_q <= {16'd0, overruns, 6'd0, !tx_busy && !tx_start, rx_avail};
      6'd2: io_q <= us;
      6'd3: io_q <= ~crc;
      6'd5: io_q <= BOARD_ID;
      6'd6: io_q <= 4 * RAM_WORDS;
      6'd7: io_q <= CLK_HZ;
      6'd10: io_q <= USE_SPRAM ? 32'd65536 : 32'd0;
      6'd11: io_q <= {31'd0, fb_busy};
      6'd12: io_q <= {23'd0, spi_busy, spi_sh};
      6'd14: io_q <= {31'd0, edge_busy || edge_start || edge_tile_start};
      6'd15: io_q <= edge_sum;
      6'd16: io_q <= {edge_gain, 5'd0, edge_max};
      default: io_q <= 32'd0;
    endcase
  end

  // ---- bus response: every slave answers in the cycle after the strobe ----
  reg [1:0] src_q;
  always @(posedge clk) begin
    mem_ready <= resetn && strobe;
    src_q <= sel_ram ? 2'd0 : sel_io ? 2'd1 : 2'd2;
  end
  assign mem_rdata = src_q == 2'd0 ? ram_q : src_q == 2'd1 ? io_q : ext_q;
endmodule

module uart_rx #(parameter DIV = 25)(input clk, input resetn, input rx, output reg valid, output reg [7:0] data);
  reg [1:0] s; reg busy; reg [15:0] cnt; reg [3:0] bitn; reg [7:0] sh;
  always @(posedge clk) begin
    s <= {s[0], rx}; valid <= 0;
    if (!resetn) begin busy <= 0; s <= 2'b11; cnt <= 0; bitn <= 0; end
    else if (!busy) begin if (!s[1]) begin busy <= 1; cnt <= DIV / 2; bitn <= 0; end end
    else if (cnt != 0) cnt <= cnt - 1;
    else begin
      cnt <= DIV - 1;
      if (bitn == 0) begin if (s[1]) busy <= 0; else bitn <= 1; end          // start bit check at mid bit
      else if (bitn <= 8) begin sh <= {s[1], sh[7:1]}; bitn <= bitn + 1; end
      else begin busy <= 0; if (s[1]) begin data <= sh; valid <= 1; end end   // stop bit
    end
  end
endmodule

module uart_tx #(parameter DIV = 25)(input clk, input resetn, output reg tx, input start, input [7:0] data, output reg busy);
  reg [15:0] cnt; reg [3:0] bitn; reg [8:0] sh;
  always @(posedge clk) begin
    if (!resetn) begin tx <= 1; busy <= 0; cnt <= 0; bitn <= 0; end
    else if (!busy) begin if (start) begin sh <= {1'b1, data}; tx <= 0; busy <= 1; cnt <= DIV - 1; bitn <= 0; end end
    else if (cnt != 0) cnt <= cnt - 1;
    else begin
      cnt <= DIV - 1;
      if (bitn == 9) busy <= 0;
      else begin tx <= sh[0]; sh <= {1'b1, sh[8:1]}; bitn <= bitn + 1; end
    end
  end
endmodule

// 16K x 32 single port RAM from two SB_SPRAM256KA blocks (behavioural model under SIM).
module spram16k32 #(parameter INIT = "") (input clk, input en, input [13:0] addr, input [31:0] wdata, input [3:0] wstrb, output [31:0] rdata);
`ifdef SIM
  reg [31:0] m [0:16383]; reg [31:0] q; integer b, i0;
  initial begin for (i0 = 0; i0 < 16384; i0 = i0 + 1) m[i0] = 0; if (INIT != "") $readmemh(INIT, m); end
  always @(posedge clk) if (en) begin
    q <= m[addr];
    for (b = 0; b < 4; b = b + 1) if (wstrb[b]) m[addr][8*b +: 8] <= wdata[8*b +: 8];
  end
  assign rdata = q;
`else
  wire we = |wstrb;
  SB_SPRAM256KA lo(.ADDRESS(addr), .DATAIN(wdata[15:0]), .MASKWREN({wstrb[1], wstrb[1], wstrb[0], wstrb[0]}), .WREN(we), .CHIPSELECT(en),
    .CLOCK(clk), .STANDBY(1'b0), .SLEEP(1'b0), .POWEROFF(1'b1), .DATAOUT(rdata[15:0]));
  SB_SPRAM256KA hi(.ADDRESS(addr), .DATAIN(wdata[31:16]), .MASKWREN({wstrb[3], wstrb[3], wstrb[2], wstrb[2]}), .WREN(we), .CHIPSELECT(en),
    .CLOCK(clk), .STANDBY(1'b0), .SLEEP(1'b0), .POWEROFF(1'b1), .DATAOUT(rdata[31:16]));
`endif
endmodule
