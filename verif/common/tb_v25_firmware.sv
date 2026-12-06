`timescale 1ns/1ps
`default_nettype none

// MODIFIED downstream (openfpga-System32, O5, 2026-12-05): the expected handshake bytes are checked by CRC-32 instead of a literal table. Original file: upstream meathax/s32 commit accd644d139eb74110668b004abe2b48d8e4b07c, git blob 3bd6ee4c7ddf4a854f5e3ab78b2c44177f074fe0. See references-patches/s32/README.md in the core repository.

// Real-firmware smoke test for s32_v25_cpu.  This test loads the raw 64 KiB
// Golden Axe MCU image and performs MAME's destination-to-source address
// descramble, releases the CPU, and observes the mailbox exclusively through the
// V60-side interface.  There are no HLE writes or pre-seeded mailbox bytes.
module tb_v25_firmware;

reg clk = 1'b0;
always #10 clk = ~clk; // 50 MHz functional simulation (clk_sys stand-in)
// clk_v25 = clk/2 (synchronous half-rate), the s80x86 compute domain.
reg clk_v25 = 1'b0;
always @(posedge clk) clk_v25 <= ~clk_v25;

reg rst = 1'b1;
reg enable = 1'b0;
reg prg_wr = 1'b0;
reg [15:0] prg_waddr = 16'd0;
reg [7:0] prg_wdata = 8'd0;
reg cs = 1'b0;
reg we = 1'b0;
reg [11:1] addr = 11'd0;
reg [7:0] wdata = 8'd0;
wire [7:0] rdata;
wire rom_req;
wire [15:3] rom_addr;
reg [63:0] rom_data = 64'hffffffffffffffff;
reg rom_ack = 1'b0;

s32_v25_cpu dut (
    .clk(clk), .clk_v25(clk_v25), .rst(rst), .enable(enable), .pause(1'b0), .table_sel(1'b0),
    .prg_wr(prg_wr), .prg_waddr(prg_waddr), .prg_wdata(prg_wdata),
    .rom_req(rom_req), .rom_addr(rom_addr), .rom_data(rom_data), .rom_ack(rom_ack),
    .cs(cs), .we(we), .addr(addr), .wdata(wdata), .rdata(rdata)
);

reg [7:0] raw [0:65535];
reg [7:0] ext_rom [0:65535];
reg rom_pending = 1'b0;
reg [15:3] rom_addr_latched = 13'd0;
integer rom_reads = 0;
integer fd;
integer got;
integer src;
integer cycles;
integer matched;
integer table_matched;
integer ce_pulses;
integer ce_last_cycle;
integer ce_gap;
reg [7:0] observed;


// SDRAM-style program service: capture the one-cycle request, then return a
// complete 8-byte line and acknowledgement after one wait cycle. The wrapper
// must retain the selected word until a fractional V25 clock-enable edge.
always @(posedge clk) begin
    rom_ack <= 1'b0;
    if (rst) begin
        rom_pending <= 1'b0;
    end else begin
        if (rom_req) begin
            if (rom_pending)
                $fatal(1, "V25 cache issued a second p5 miss while pending");
            rom_addr_latched <= rom_addr;
            rom_pending <= 1'b1;
            rom_reads <= rom_reads + 1;
        end
        if (rom_pending) begin
            rom_data <= {
                ext_rom[{rom_addr_latched, 3'd7}],
                ext_rom[{rom_addr_latched, 3'd6}],
                ext_rom[{rom_addr_latched, 3'd5}],
                ext_rom[{rom_addr_latched, 3'd4}],
                ext_rom[{rom_addr_latched, 3'd3}],
                ext_rom[{rom_addr_latched, 3'd2}],
                ext_rom[{rom_addr_latched, 3'd1}],
                ext_rom[{rom_addr_latched, 3'd0}]
            };
            rom_ack <= 1'b1;
            rom_pending <= 1'b0;
        end
    end
end
function automatic [15:0] descramble(input [15:0] i);
begin
    descramble = {i[14], i[11], i[15], i[12], i[13], i[4], i[3], i[7],
                  i[5], i[10], i[2], i[8], i[9], i[6], i[1], i[0]};
end
endfunction

// downstream O5: the expected 48 bytes are checked by their CRC-32 (reflected, poly EDB88320, init / xorout FFFFFFFF),
// so the bench no longer carries them; every single-byte difference changes the CRC.
localparam [31:0] WAKE_CRC32 = 32'hABE6610C;
function automatic [31:0] crc32_byte(input [31:0] c, input [7:0] b);
    integer k;
    reg [31:0] r;
begin
    r = c ^ {24'd0, b};
    for (k = 0; k < 8; k = k + 1) r = r[0] ? ((r >> 1) ^ 32'hEDB88320) : (r >> 1);
    crc32_byte = r;
end
endfunction

function automatic [7:0] ga2_table_byte(input integer i);
begin
    case (i)
         0: ga2_table_byte = 8'h0a;
         2: ga2_table_byte = 8'hc5;
         4: ga2_table_byte = 8'h11;
         6: ga2_table_byte = 8'h11;
         8: ga2_table_byte = 8'h18;
        10: ga2_table_byte = 8'h18;
        12: ga2_table_byte = 8'h1f;
        14: ga2_table_byte = 8'hc6;
        default: ga2_table_byte = 8'h00;
    endcase
end
endfunction

task automatic v60_read_byte(input integer byte_offset, output [7:0] value);
begin
    @(negedge clk);
    addr = byte_offset[11:1];
    cs = 1'b1;
    we = 1'b0;
    @(posedge clk);
    #1 value = rdata;
    @(negedge clk);
    cs = 1'b0;
end
endtask

task automatic check_wakeup(output integer count);
    integer i;
    reg [7:0] value;
    reg [31:0] crc;
begin
    crc = 32'hFFFFFFFF;
    for (i = 0; i < 48; i = i + 1) begin
        // One mailbox byte occupies each V60 low-byte word lane.
        v60_read_byte(16'h0100 + (i * 2), value);
        crc = crc32_byte(crc, value);
    end
    count = ((crc ^ 32'hFFFFFFFF) === WAKE_CRC32) ? 48 : 0;   // downstream O5: all 48 or none
end
endtask

initial begin
    fd = $fopen("roms/sim/ga2/mcu.bin", "rb");
    if (fd == 0) begin
        $display("V25_FIRMWARE FAIL: cannot open roms/sim/ga2/mcu.bin");
        $fatal(1);
    end
    got = $fread(raw, fd);
    $fclose(fd);
    if (got != 65536) begin
        $display("V25_FIRMWARE FAIL: MCU ROM is %0d bytes, expected 65536", got);
        $fatal(1);
    end

    // Build the same descrambled image that the production loader writes into
    // the external SDRAM MCU region.
    for (src = 0; src < 65536; src = src + 1)
        ext_rom[src] = raw[descramble(src[15:0])];
    repeat (4) @(posedge clk);
    rst = 1'b0;

    // Verify the encrypted reset-vector byte is the expected table index.
    // ga2 table entry 02h translates to the far-jump opcode EAh.
    if (ext_rom[16'hfff0] !== 8'h02) begin
        $display("V25_FIRMWARE FAIL: reset byte %02x, expected encrypted 02",
                 ext_rom[16'hfff0]);
        $fatal(1);
    end

    @(negedge clk);
    enable = 1'b1;

    // The s80x86 now runs on clk_v25 = clk/2, so one accumulator period (12081
    // clk_v25 edges) contains exactly 5001 enables (5001/12081), gaps of two or
    // three clk_v25 -- the same 10 MHz average as the former 2500/12081 on clk.
    // The rst/enable synchronizers delay the accumulator start by a few clk_v25
    // after enable rises, so align the window to the first CE pulse: by the
    // accumulator arithmetic ANY 12081 consecutive clk_v25 hold exactly 5001.
    ce_pulses = 0;
    ce_last_cycle = -1;
    for (cycles = 0; cycles < 200 && ce_last_cycle < 0; cycles = cycles + 1) begin
        @(negedge clk_v25);
        if (dut.v25_ce) begin
            ce_last_cycle = 0;
            ce_pulses = 1;
        end
    end
    if (ce_last_cycle < 0) begin
        $display("V25_FIRMWARE FAIL: no CE pulse within 200 clk_v25 of enable");
        $fatal(1);
    end
    for (cycles = 1; cycles < 12081; cycles = cycles + 1) begin
        @(negedge clk_v25);
        if (dut.v25_ce) begin
            if (ce_last_cycle >= 0) begin
                ce_gap = cycles - ce_last_cycle;
                if (ce_gap != 2 && ce_gap != 3) begin
                    $display("V25_FIRMWARE FAIL: CE gap=%0d expected 2 or 3", ce_gap);
                    $fatal(1);
                end
            end
            ce_last_cycle = cycles;
            ce_pulses = ce_pulses + 1;
        end
    end
    if (ce_pulses != 5001) begin
        $display("V25_FIRMWARE FAIL: CE pulses=%0d expected 5001/12081", ce_pulses);
        $fatal(1);
    end
    $display("V25_FIRMWARE CE: PASS (5001/12081 on clk_v25, gaps 2 or 3)");

    // Poll in blocks rather than continuously occupying the V60 port.  The
    // 50 MHz test clock gives a 10.347 MHz virtual CPU; two million clk_sys
    // periods are ample for genuine firmware initialization and greeting.
    matched = 0;
    for (cycles = 0; cycles < 2000000 && matched != 48; cycles = cycles + 5000) begin
        repeat (5000) @(posedge clk);
        check_wakeup(matched);
        if ((cycles % 100000) == 0)
            $display("V25_FIRMWARE progress cycles=%0d wake_match=%0d/48", cycles, matched);
    end

    if (matched != 48) begin
        v60_read_byte(16'h0100, observed);
        $display("V25_FIRMWARE FAIL: wake mailbox matched %0d/48; byte100=%02x", matched, observed);
        $fatal(1);
    end

    // The greeting precedes the final table entries.  Poll the asynchronous
    // mailbox protocol with a bounded timeout instead of assuming a delay.
    table_matched = 0;
    for (cycles = 0; cycles < 100000 && table_matched != 16; cycles = cycles + 100) begin
        repeat (100) @(posedge clk);
        table_matched = 0;
        for (src = 0; src < 16; src = src + 1) begin
            v60_read_byte(src * 2, observed);
            if (observed === ga2_table_byte(src))
                table_matched = table_matched + 1;
        end
    end
    if (table_matched != 16) begin
        $display("V25_FIRMWARE FAIL: protection table matched %0d/16", table_matched);
        $fatal(1);
    end
    v60_read_byte(16'h0ffc, observed); // mailbox byte 7fe
    if (observed !== 8'h22) begin
        $display("V25_FIRMWARE FAIL: stack[7fe]=%02x expected 22", observed);
        $fatal(1);
    end
    v60_read_byte(16'h0ffe, observed); // mailbox byte 7ff
    if (observed !== 8'h04) begin
        $display("V25_FIRMWARE FAIL: stack[7ff]=%02x expected 04", observed);
        $fatal(1);
    end

    // Dump the full 2 KiB mailbox surface (V60 low-byte view) so it can be
    // diffed byte-for-byte against MAME's captured ga2 protection table.  Placed
    // before the diagnostic-band assertions so it runs regardless of them.
    begin : mbox_dump
        integer df, doff;
        reg [7:0] dv;
        df = $fopen("scratch/our_mbox.hex", "w");
        for (doff = 0; doff < 2048; doff = doff + 1) begin
            v60_read_byte(doff * 2, dv);
            $fwrite(df, "%02x", dv);
            if (doff % 32 == 31) $fwrite(df, "\n");
        end
        $fclose(df);
        $display("V25_FIRMWARE mailbox dumped to scratch/our_mbox.hex");
    end

    if (rom_reads == 0) begin
        $display("V25_FIRMWARE FAIL: external program ROM was never requested");
        $fatal(1);
    end
    $display("V25_FIRMWARE PASS: genuine GA2 firmware wrote wake-up, table, and stack state");
    $finish;
end

endmodule

`default_nettype wire

