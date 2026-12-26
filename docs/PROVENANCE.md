# Source provenance
Engine: supplied Phase 3.12 CMOS5L trial, with observation-only engine ports; production wrapper replaces trial byte adapter. Host SPI: based on provided host_spi_ctrl_v2 (rewritten state machine). CSR decode: provided csr_bus_decode design adapted into consolidated production top. IRQ/LA: updated merged team package v2.1, with new result latch/recovery ordering, idle gating and LA completion signal. Prior Phase3.10 independent vector and protocol/ISA tests copied from the user's own release, with top module instantiation names updated to Phase 3.12. Host assembler v3 taken from same ISA release. Hashes below identify the supplied integration inputs.
a1ac5eafc85547bd10959d8535f7d1c6e0807870927f748bb30c200035babc42  phase3_12_cmos5l_trial.zip
75984572ae111203aec77870545d5ec025e8c0d70aa505b8e354da558aba551a  upload/irq_la_merged_v2.zip
1712da03991bf29f152e5557948867ad36fd52cc474badc8677ca27214de87fe  upload/host_spi_ctrl_v2.v
ce15057a53e837121afc7f54a6e372cd489ca74e9419e12e61a444f08c0333bc  upload/csr_bus_decode.v
