"""MicroPython SPI driver for Waveshare 4.26\" e-Paper HAT (SSD1677, 800x480)."""

import time

import config

_RAM_CHUNK_SIZE = 4096


class EPD4in26:
    """Drives the Waveshare 4.26-inch black-and-white e-Paper panel over SPI."""

    def __init__(
        self,
        spi=None,
        cs=None,
        dc=None,
        rst=None,
        busy=None,
        width: int = config.EPAPER_WIDTH,
        height: int = config.EPAPER_HEIGHT,
    ) -> None:
        self.width = width
        self.height = height
        if spi is None or cs is None or dc is None or rst is None or busy is None:
            from machine import Pin, SPI

            self._spi = SPI(
                config.PICO_SPI_ID,
                baudrate=config.PICO_SPI_BAUDRATE,
                polarity=0,
                phase=0,
                sck=Pin(config.PICO_PIN_SCK),
                mosi=Pin(config.PICO_PIN_MOSI),
            )
            self._cs = Pin(config.PICO_PIN_CS, Pin.OUT, value=1)
            self._dc = Pin(config.PICO_PIN_DC, Pin.OUT, value=0)
            self._rst = Pin(config.PICO_PIN_RST, Pin.OUT, value=1)
            self._busy = Pin(config.PICO_PIN_BUSY, Pin.IN)
        else:
            self._spi = spi
            self._cs = cs
            self._dc = dc
            self._rst = rst
            self._busy = busy

    def reset(self) -> None:
        """Perform a hardware reset pulse on the SSD1677 controller."""
        self._rst.value(1)
        time.sleep(0.02)
        self._rst.value(0)
        time.sleep(0.02)
        self._rst.value(1)
        time.sleep(0.02)

    def send_command(self, command: int) -> None:
        """Send a single command byte to the display controller."""
        self._dc.value(0)
        self._cs.value(0)
        self._spi.write(bytes([command]))
        self._cs.value(1)

    def send_data(self, data) -> None:
        """Send one integer byte or a bytes/bytearray payload to the controller."""
        self._dc.value(1)
        self._cs.value(0)
        if isinstance(data, int):
            self._spi.write(bytes([data]))
        else:
            self._spi.write(data)
        self._cs.value(1)

    def wait_until_idle(self, timeout_seconds: int = 15) -> None:
        """Poll BUSY pin until controller reports ready (0) or timeout elapses."""
        deadline = time.time() + timeout_seconds
        while self._busy.value() == 1 and time.time() < deadline:
            time.sleep(0.05)

    def init(self) -> None:
        """Initialize the SSD1677 controller for full 800x480 B&W refresh."""
        self.reset()
        self.wait_until_idle()

        self.send_command(0x12)  # Software reset
        self.wait_until_idle()

        self.send_command(0x18)  # Internal temperature sensor
        self.send_data(0x80)

        self.send_command(0x0C)  # Booster soft-start control
        self.send_data(bytes([0xAE, 0xC7, 0xC3, 0xC0, 0x80]))

        self.send_command(0x01)  # Driver output control (480 lines: 0x01DF)
        self.send_data(bytes([0xDF, 0x01, 0x02]))

        self.send_command(0x3C)  # Border waveform control
        self.send_data(0x01)

        self.send_command(0x11)  # Data entry mode (X increment, Y increment)
        self.send_data(0x03)

        # RAM X window: 0..799 (0x031F)
        self.send_command(0x44)
        self.send_data(bytes([0x00, 0x00, 0x1F, 0x03]))

        # RAM Y window: 0..479 (0x01DF)
        self.send_command(0x45)
        self.send_data(bytes([0x00, 0x00, 0xDF, 0x01]))

        # Set RAM X/Y address counters to origin (0, 0)
        self.send_command(0x4E)
        self.send_data(bytes([0x00, 0x00]))
        self.send_command(0x4F)
        self.send_data(bytes([0x00, 0x00]))
        self.wait_until_idle()

    def display(self, buffer) -> None:
        """Write an 800x480 1-bit framebuffer (48,000 bytes) and trigger refresh."""
        self.send_command(0x24)  # Write B/W RAM
        view = memoryview(buffer)
        total = len(view)
        offset = 0
        while offset < total:
            end = min(offset + _RAM_CHUNK_SIZE, total)
            self.send_data(view[offset:end])
            offset = end

        self.send_command(0x22)  # Display update control 2 (full refresh)
        self.send_data(0xF7)
        self.send_command(0x20)  # Master activation
        self.wait_until_idle()

    def sleep(self) -> None:
        """Put the panel into deep sleep to protect the e-ink glass."""
        self.send_command(0x10)
        self.send_data(0x01)
        time.sleep(0.1)

    def close(self) -> None:
        """Release the SPI bus if supported by the active hardware driver."""
        if hasattr(self._spi, "deinit"):
            self._spi.deinit()
