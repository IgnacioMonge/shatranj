/* Keep the driver state, I/O and close shared across overlay changes.
   LINK and MQTT_CONNECT each link the connection code locally. */
#include "lib/spxn/spxn_state_data.c"
#include "lib/spxn/spxn_listen_fd_data.c"
#include "lib/spxn/spxn_conn_fd_data.c"
#include "lib/spxn/spxn_have_listen_data.c"
#include "lib/spxn/spxn_poll_in_data.c"
#include "lib/spxn/spxn_rom_close.c"
#include "lib/spxn/spxn_detect.c"
#include "lib/spxn/spxn_internal_stream_fd.c"
#include "lib/spxn/spxn_poll.c"
#include "lib/spxn/spxn_send.c"
#include "lib/spxn/spxn_recv.c"
#include "lib/spxn/spxn_close.c"
