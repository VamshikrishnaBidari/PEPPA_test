; UART TX 8N1 on GPIO0 of engine 1 (uio[4]), 8 ticks per bit. Low 8 bits of each word, LSB first.
loop:
    pull block, 8
    set pins, 0 [7]        ; start bit
    out pins.rpt, 8 [7]    ; 8 data bits
    set pins, 1 [7]        ; stop bit
    jmp loop
