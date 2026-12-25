; Démo BernEMU : ramasse les pièces avec la croix directionnelle.
; Écrite pour BernEMU, sans contenu tiers. Assembleur ca65.
.segment "HEADER"
  .byte "NES",$1A,1,1,0,0,0,0,0,0,0,0,0,0

.segment "ZEROPAGE"
px:    .res 1
py:    .res 1
cx:    .res 1
cy:    .res 1
tens:  .res 1
ones:  .res 1
pad:   .res 1
rnd:   .res 1
ready: .res 1
beep:  .res 1

oam = $0200

.segment "CODE"
reset:
  sei
  cld
  ldx #$40
  stx $4017
  ldx #$FF
  txs
  inx
  stx $2000
  stx $2001
  stx $4010
: bit $2002
  bpl :-
  lda #0
clear:
  sta $0000,x
  sta $0100,x
  sta $0300,x
  inx
  bne clear
  lda #$FE
: sta oam,x
  inx
  bne :-
: bit $2002
  bpl :-

  lda #$3F
  sta $2006
  lda #0
  sta $2006
: lda palette,x
  sta $2007
  inx
  cpx #32
  bne :-

  ; fond : 1024 octets à zéro
  lda #$20
  sta $2006
  lda #0
  sta $2006
  ldx #0
  ldy #4
: sta $2007
  inx
  bne :-
  dey
  bne :-

  ; titre
  lda #$20
  sta $2006
  lda #$86
  sta $2006
  ldx #0
: lda title,x
  beq :+
  sta $2007
  inx
  bne :-
:
  ; cadre : deux lignes horizontales
  lda #$20
  jsr hline
  lda #$23
  jsr hline

  lda #120
  sta px
  sta py
  lda #60
  sta cx
  lda #100
  sta cy
  lda #$5A
  sta rnd
  lda #$0F
  sta $4015
  lda #0
  sta $2005
  sta $2005
  lda #$80
  sta $2000
  lda #$1E
  sta $2001

main:
  lda ready
  beq main
  lda #0
  sta ready
  jsr readpad
  jsr step
  jsr collide
  jsr draw
  jmp main

hline:            ; A = page ($20 : haut, $23 : bas)
  sta $2006
  cmp #$20
  beq :+
  lda #$60
  bne :++
: lda #$C0
: sta $2006
  ldx #32
  lda #3
: sta $2007
  dex
  bne :-
  rts

readpad:
  lda #1
  sta $4016
  sta pad
  lsr a
  sta $4016
: lda $4016
  and #3
  cmp #1
  rol pad
  bcc :-
  rts

step:             ; pad = A B Select Start Haut Bas Gauche Droite
  lda pad
  and #$08
  beq :+
  lda py
  cmp #58
  bcc :+
  dec py
  dec py
: lda pad
  and #$04
  beq :+
  lda py
  cmp #204
  bcs :+
  inc py
  inc py
: lda pad
  and #$02
  beq :+
  lda px
  cmp #10
  bcc :+
  dec px
  dec px
: lda pad
  and #$01
  beq :+
  lda px
  cmp #238
  bcs :+
  inc px
  inc px
: rts

collide:
  jsr random
  lda px
  sec
  sbc cx
  clc
  adc #8
  cmp #17
  bcs done
  lda py
  sec
  sbc cy
  clc
  adc #8
  cmp #17
  bcs done
  jsr random
  and #$7F
  adc #50
  sta cx
  jsr random
  and #$7F
  adc #64
  sta cy
  ; petit son
  lda #$9F
  sta $4000
  lda #$00
  sta $4001
  lda #$70
  sta $4002
  lda #$08
  sta $4003
  lda #6
  sta beep
  inc ones
  lda ones
  cmp #10
  bcc done
  lda #0
  sta ones
  inc tens
  lda tens
  cmp #10
  bcc done
  lda #0
  sta tens
done:
  lda beep
  beq :+
  dec beep
  bne :+
  lda #$90
  sta $4000
: rts

random:
  lda rnd
  asl a
  bcc :+
  eor #$1D
: sta rnd
  rts

draw:
  lda py
  sta oam
  lda #1
  sta oam+1
  lda #0
  sta oam+2
  sta oam+10
  sta oam+14
  lda px
  sta oam+3
  lda cy
  sta oam+4
  lda #2
  sta oam+5
  lda #1
  sta oam+6
  lda cx
  sta oam+7
  lda #31
  sta oam+8
  sta oam+12
  lda tens
  ora #$30
  sta oam+9
  lda ones
  ora #$30
  sta oam+13
  lda #200
  sta oam+11
  lda #208
  sta oam+15
  rts

nmi:
  pha
  lda #0
  sta $2003
  lda #$02
  sta $4014
  lda #0
  sta $2005
  sta $2005
  lda #1
  sta ready
  pla
irq:
  rti

palette:
  .byte $01,$30,$28,$16, $01,$30,$28,$16, $01,$30,$28,$16, $01,$30,$28,$16
  .byte $01,$28,$0F,$0F, $01,$27,$30,$30, $01,$30,$28,$16, $01,$30,$28,$16
title:
  .byte "BERNEMU DEMO",0

.segment "VECTORS"
  .word nmi, reset, irq

.segment "CHARS"
  .incbin "demo.chr"
