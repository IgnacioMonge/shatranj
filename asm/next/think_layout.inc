; Page 90 of the CPU engine, mapped at 0x8000: asm/next/think_page.asm, called
; through computer_gate with the low byte of a service in L.
computer_page     EQU 88               ; 88 to 91: the engine in MMU 1, 3, 4 and 5
computer_fast_page EQU 14              ; bank 7 page 14 holds the 0-wait copy of page 88
think_org         EQU 0x8000           ; the frame interrupt of the engine
think_load        EQU think_org + 13
think_search      EQU think_load + 3
think_slice       EQU think_load + 6
think_turn        EQU think_load + 9
think_reply       EQU think_load + 12
think_cancel      EQU think_load + 15
think_nn_defer    EQU think_load + 18
think_entry       EQU think_load + 21
