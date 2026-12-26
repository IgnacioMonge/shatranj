/* Both connection overlays run this directly, including rollback through
   the resident spxn_close_a when the ROM refuses CONNECT. */
#include "lib/spxn/spxn_rom_socket.c"
#include "lib/spxn/spxn_connect_stream.c"
#include "lib/spxn/spxn_connect.c"
