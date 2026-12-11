"""Hand-plotted curves for the legacy and opaque Miku drafts."""

import argparse
import math
import re
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

W, H, S = 854, 480, 3
size = W * S, H * S
layers = {}
paper_layers = {}
metadata = {}
current = ""


def layer(name, comment, *marks):
    global current
    current = name
    layers[name] = Image.new("L", size)
    paper_layers[name] = Image.new("L", size)
    metadata[name] = comment, marks


def contour(path):
    tokens = iter(re.findall(r"[MLCQZ]|-?\d+(?:\.\d+)?", path))
    points = []
    for op in tokens:
        if op == "Z":
            points.append(points[0])
            continue
        count = {"M": 1, "L": 1, "Q": 2, "C": 3}[op]
        coords = [(float(next(tokens)), float(next(tokens))) for _ in range(count)]
        if count == 1:
            points.extend(coords)
            continue
        controls = [points[-1], *coords]
        length = sum(math.dist(a, b) for a, b in zip(controls, controls[1:]))
        steps = max(6, math.ceil(length / 2))
        for i in range(1, steps + 1):
            t = i / steps
            weights = [math.comb(count, j) * t**j * (1-t)**(count-j) for j in range(count+1)]
            points.append(tuple(sum(w * point[k] for w, point in zip(weights, controls)) for k in range(2)))
    return [(round(x * S), round(y * S)) for x, y in points]


def paper(stencil):
    layers[current] = ImageChops.subtract(layers[current], stencil)
    paper_layers[current] = ImageChops.lighter(paper_layers[current], stencil)


def shape(path, fill="white", line=2.6):
    points = contour(path)
    if fill == "white":
        stencil = Image.new("L", size)
        ImageDraw.Draw(stencil).polygon(points, fill=255)
        paper(stencil)
    if fill == "black":
        ImageDraw.Draw(layers[current]).polygon(points, fill=255)
    if line:
        ImageDraw.Draw(layers[current]).line(points, fill=255, width=round(line*S), joint="curve")


def line(path, width=1.25):
    shape(path, fill=None, line=width)


def oval(x, y, rx, ry, fill="black", width=0):
    box = tuple(round(n*S) for n in (x-rx, y-ry, x+rx, y+ry))
    if fill == "white":
        stencil = Image.new("L", size)
        ImageDraw.Draw(stencil).ellipse(box, fill=255)
        paper(stencil)
    if fill == "black":
        ImageDraw.Draw(layers[current]).ellipse(box, fill=255)
    if width:
        ImageDraw.Draw(layers[current]).ellipse(box, outline=255, width=round(width*S))


def tapered(path):
    shape(path, "black", 0)


layer("backdrop", "Dashed orbit and a few small sparkles behind the singer.")
for first, stop in [(185, 215), (220, 260), (264, 303), (308, 350), (5, 43), (48, 83), (98, 155), (159, 180)]:
    points = []
    for angle in range(first, stop + 1):
        radians = math.radians(angle)
        x = 427 + 323 * math.cos(radians)
        y = 236 + 197 * math.sin(radians)
        points.append((round(x*S), round(y*S)))
    ImageDraw.Draw(layers[current]).line(points, fill=255, width=2)
for x, y, r in [(113, 132, 9), (709, 105, 10), (742, 163, 4), (118, 280, 4), (727, 402, 7), (312, 50, 5)]:
    tapered(f"M {x} {y-r} Q {x+1} {y-1} {x+r} {y} Q {x+1} {y+1} {x} {y+r} Q {x-1} {y+1} {x-r} {y} Q {x-1} {y-1} {x} {y-r} Z")
for x, y in [(138, 117), (730, 117), (106, 300), (743, 392), (697, 83), (320, 35)]:
    oval(x, y, 1.35, 1.35)

layer("left-twin-tail", "The broad sweep falls behind the shoulder and splits into tapered locks.",
      "left-tie 333 99", "left-tip 96 414")
shape("M 342 105 C 315 59 273 50 245 77 C 214 105 223 156 206 198 C 187 246 132 269 105 318 C 86 350 83 389 96 414 C 91 375 115 344 142 326 C 122 350 117 382 122 406 C 129 370 158 355 186 335 C 171 353 167 385 146 414 C 178 399 208 378 223 353 C 217 388 193 427 173 447 C 221 433 260 397 280 354 C 315 285 288 219 311 164 C 320 141 332 128 349 117 Z")
tapered("M 340 107 C 304 81 280 98 271 136 C 260 183 258 220 227 257 C 193 298 144 313 121 355 C 138 311 179 290 210 259 C 247 222 249 175 259 135 C 272 93 296 78 340 107 Z")
tapered("M 348 111 C 309 122 282 162 277 224 C 274 288 283 347 234 405 C 217 424 197 436 173 447 C 221 433 260 397 280 354 C 315 285 288 219 311 164 C 320 141 332 128 349 117 Z")
line("M 300 78 C 271 61 243 85 238 125 C 233 166 226 199 209 224", 1.15)
line("M 248 116 C 240 146 244 179 228 209", 1)
line("M 221 242 C 196 279 152 290 127 324", 1.25)
line("M 254 230 C 237 284 196 306 171 335", 1.3)
line("M 262 249 C 260 295 242 331 212 362", 1)
line("M 253 318 C 242 353 228 373 202 394", 1.1)
for i in range(8):
    line(f"M {147+5*i} {315-3*i} Q {151+5*i} {310-3*i} {154+5*i} {303-3*i}", .7)

layer("right-twin-tail", "Lifted tail opens out into a ribbon shape and curls back behind the sleeve.",
      "right-tie 532 103", "right-tip 651 444")
shape("M 515 100 C 552 58 603 55 627 83 C 653 113 637 157 657 195 C 678 236 739 247 767 292 C 797 339 778 385 739 409 C 754 391 754 368 748 351 C 744 399 699 432 651 444 C 681 421 702 393 707 369 C 679 397 654 412 621 419 C 655 393 661 369 655 337 C 650 308 620 288 591 262 C 556 228 573 177 553 140 C 542 120 529 112 512 111 Z")
tapered("M 518 107 C 562 73 594 82 605 119 C 617 160 607 223 643 257 C 665 278 710 295 731 323 C 704 297 669 296 638 272 C 587 232 605 165 591 128 C 578 96 550 99 518 107 Z")
tapered("M 520 108 C 561 106 583 141 585 189 C 587 223 591 241 617 261 C 648 285 665 304 676 335 C 688 370 663 401 621 419 C 655 393 661 369 655 337 C 650 308 620 288 591 262 C 556 228 573 177 553 140 C 542 120 529 112 512 111 Z")
tapered("M 704 325 C 749 351 727 409 651 444 C 702 432 745 399 748 351 C 744 341 737 331 725 326 Q 715 323 704 325 Z")
tapered("M 753 303 C 780 339 767 378 739 409 C 778 385 797 339 767 292 Z")
line("M 598 79 C 622 92 624 120 623 148 C 622 187 635 211 660 229")
line("M 641 174 C 649 227 694 239 725 261", 1.35)
line("M 654 239 C 686 261 725 269 748 303", 1.2)
line("M 641 283 C 685 310 709 333 696 359", 1.4)
line("M 682 351 C 684 369 675 383 663 394", .95)
line("M 748 317 Q 762 337 756 358", .9)

layer("uniform", "Sleeveless concert uniform with a standing collar and detached dark sleeves.",
      "left-shoulder 345 317", "right-shoulder 519 314")
# Bare upper arms and the shoulder silhouette.
shape("M 354 315 C 331 312 307 318 296 339 C 286 358 287 389 283 414 L 279 457 L 324 460 L 360 344 Z")
shape("M 511 315 C 531 314 550 317 563 335 C 578 357 573 380 590 419 L 611 458 L 557 463 L 511 369 Z")
tapered("M 299 342 C 294 367 299 385 288 408 L 283 414 C 287 388 285 360 299 342 Z")
tapered("M 565 345 C 576 369 575 393 590 419 L 584 427 C 573 410 568 390 565 370 Z")
shape("M 285 384 Q 300 375 327 381 L 341 397 L 319 469 L 261 460 Q 279 421 285 384 Z", "black")
shape("M 285 385 Q 305 380 331 385 L 332 391 Q 308 387 282 394 Z", "white", 0)
shape("M 278 431 Q 292 432 310 429 L 299 453 Q 284 456 271 451 Z", "white", 0.9)
line("M 280 438 L 300 437", 1.1)
line("M 277 444 L 297 443", 1.1)
shape("M 562 387 Q 571 376 582 376 C 587 403 600 435 618 460 L 553 468 L 535 429 Z", "black")
shape("M 551 395 Q 565 383 583 382 L 585 389 Q 567 389 549 404 Z", "white", 0)
shape("M 568 421 Q 581 414 591 414 Q 596 427 602 438 Q 586 438 573 445 Z", "white", 1)
line("M 573 427 Q 583 422 594 422", 1.15)
line("M 576 434 Q 585 429 597 429", 1.15)
# Vest and angular piping.
shape("M 356 309 C 363 304 376 302 389 291 L 463 290 C 480 298 494 302 513 309 L 531 337 C 516 369 524 396 536 414 L 550 468 Q 431 480 306 468 L 316 414 C 333 385 331 352 337 327 Z")
tapered("M 356 310 C 348 333 357 368 343 399 C 329 429 331 453 326 470 L 306 468 L 316 414 C 333 385 331 352 337 327 Z")
tapered("M 500 306 L 513 309 L 531 337 C 516 369 524 396 536 414 L 550 468 L 522 470 C 518 434 502 415 500 388 C 497 363 503 338 500 306 Z")
shape("M 339 338 L 345 332 C 344 360 348 377 332 406 C 318 433 320 451 316 467 L 312 467 C 317 441 317 429 327 407 C 341 378 339 363 339 338 Z", "white", 0)
shape("M 515 323 L 520 328 C 506 352 511 393 522 415 C 531 435 539 455 540 468 L 535 469 C 532 447 524 430 516 410 C 506 383 503 352 515 323 Z", "white", 0)
line("M 367 332 C 362 352 365 367 372 382", 1.2)
line("M 482 334 C 491 355 484 372 481 385", 1.2)
tapered("M 357 420 Q 371 412 384 414 Q 371 417 363 423 Z")
tapered("M 482 401 Q 501 407 511 421 Q 498 412 484 409 Z")
line("M 369 460 Q 381 446 398 442", 1.3)
line("M 487 448 Q 498 451 508 462", 1.3)
shape("M 460 362 L 486 357 L 487 365 L 461 370 Z", "black", 0)
shape("M 464 363 L 481 360 L 481 362 L 464 365 Z", "white", 0)

layer("collar-and-tie", "Split collar frames a long, dark necktie with a narrow white highlight.",
      "tie-knot 431 325", "tie-tip 423 467")
shape("M 400 244 Q 428 254 457 240 C 453 261 454 283 465 297 L 432 325 L 391 297 C 402 286 403 265 400 244 Z")
tapered("M 402 249 Q 430 256 456 245 L 454 260 Q 431 275 402 269 Z")
line("M 407 274 Q 411 290 421 301", 1.15)
line("M 451 269 Q 446 282 444 293", 1.15)
shape("M 390 287 L 425 313 L 409 342 L 381 309 Z")
shape("M 464 285 L 435 313 L 453 340 L 476 307 Z")
line("M 386 309 L 408 333 L 420 314", 1)
line("M 470 308 L 453 331 L 442 314", 1)
shape("M 425 328 L 441 328 L 449 447 L 424 469 L 404 451 Z", "black", 2.4)
shape("M 430 341 L 426 405 L 413 448 L 409 450 L 419 409 Z", "white", 0)
shape("M 431 447 L 443 438 L 444 443 L 428 458 Z", "white", 0)
shape("M 415 317 L 446 315 L 443 332 L 432 341 L 420 332 Z", "black", 2.1)
line("M 415 317 L 446 315", 2.4)
shape("M 424 322 Q 431 324 440 320 L 438 324 Q 430 327 425 325 Z", "white", 0)
# Miku's arm marking, drawn without a font.
shape("M 537 339 Q 541 335 544 339 L 547 350 Q 547 355 542 355 Q 539 355 538 351 Z", "black", 0)
shape("M 540 341 L 542 340 L 545 351 L 543 352 Z", "white", 0)
tapered("M 547 338 L 551 334 L 554 334 L 559 351 L 556 352 L 551 338 L 548 340 Z")
line("M 540 359 L 559 354", 1.25)

layer("face-outline", "Soft jaw, small ears, and a slight turn toward the right.",
      "chin 434 261", "nose 440 211")
shape("M 343 124 C 354 98 391 86 430 89 C 470 90 503 117 514 148 L 509 170 C 522 163 531 174 526 191 C 524 202 516 209 507 211 C 500 233 477 251 446 261 C 436 264 429 264 419 261 C 384 251 361 231 352 210 C 339 207 330 193 332 179 C 333 173 337 170 344 173 Z")
line("M 339 183 Q 345 177 351 190 L 351 198", 1.25)
line("M 511 182 Q 517 174 521 182 Q 521 188 516 193", 1.25)
tapered("M 410 245 Q 429 259 447 255 L 455 254 Q 442 262 433 261 Q 418 258 410 245 Z")
line("M 441 201 C 439 206 438 208 435 211 Q 438 213 442 212", 1.25)
oval(446, 213, 1.15, .9)

layer("front-hair", "Angled bangs and long cheek locks. White channels separate locks.",
      "crown 420 38", "bang-tip 417 173")
shape("M 345 209 C 324 193 317 162 319 126 C 321 78 358 43 405 37 C 463 28 508 49 531 88 C 550 123 544 169 523 198 L 513 181 C 512 154 499 134 486 114 C 492 136 488 153 479 163 C 478 147 470 134 463 127 C 459 147 451 158 442 166 C 444 151 438 141 432 130 C 429 147 423 163 417 173 C 417 157 411 144 400 132 C 392 149 380 159 366 165 L 362 184 L 350 191 Z")
tapered("M 530 91 C 550 125 544 171 523 198 L 513 181 C 512 154 499 134 486 114 C 489 121 490 126 490 130 C 512 148 518 152 519 175 C 529 160 539 123 530 91 Z")
tapered("M 486 114 C 491 104 488 93 485 85 C 502 115 500 149 479 163 C 484 145 486 129 486 114 Z")
tapered("M 463 127 Q 466 106 458 93 Q 475 115 464 143 Q 458 156 442 166 Q 461 143 463 127 Z")
tapered("M 432 130 C 432 157 423 165 417 173 C 421 157 420 140 414 116 Q 426 126 432 130 Z")
tapered("M 320 128 C 322 162 334 184 347 194 L 345 209 C 324 193 317 162 319 126 Z")
line("M 330 107 C 341 75 372 51 403 46", 1.3)
line("M 340 114 C 353 81 381 62 404 57")
line("M 350 137 C 359 105 378 84 400 75", 1.4)
line("M 366 153 Q 390 133 394 105", 1.2)
line("M 410 58 C 406 84 405 104 416 126", 1.35)
line("M 421 46 C 425 65 427 88 435 111", 1.6)
line("M 431 51 C 441 70 444 93 449 108")
line("M 449 55 C 469 67 483 91 485 108")
line("M 465 45 C 488 53 507 73 517 97", 1.3)
line("M 497 67 C 512 86 519 100 522 120", 1.1)
# Long front locks sit in front of the silhouette and the ears.
shape("M 364 116 C 352 135 343 153 345 184 C 346 211 352 231 342 253 C 364 237 371 215 366 187 C 363 165 362 142 373 126 Q 373 119 364 116 Z", "white", 2.25)
tapered("M 346 178 C 343 206 355 229 342 253 C 364 237 371 215 366 187 C 363 165 362 142 373 126 C 358 147 359 173 361 189 C 365 215 359 232 348 244 C 353 223 345 198 346 178 Z")
line("M 358 142 C 349 165 350 190 355 210", 1)
shape("M 496 122 C 514 138 521 156 522 180 C 520 215 509 240 511 260 C 491 238 498 211 501 185 C 504 161 499 144 492 132 Z", "white", 2.4)
tapered("M 510 145 C 522 167 520 189 516 212 C 513 229 506 245 511 260 C 491 238 498 211 501 185 C 502 217 497 226 506 245 C 505 233 510 216 512 201 C 515 179 515 159 510 145 Z")
line("M 503 146 C 510 162 510 182 507 197", 1)

layer("expression", "Large eyes with reflected stage light, a soft smile, and short cheek marks.",
      "left-eye 395 184", "right-eye 463 183", "mouth 440 231")
line("M 370 167 Q 382 159 396 163", 1.5)
line("M 451 164 Q 466 157 485 164", 1.5)
shape("M 369 183 C 382 169 403 168 417 181 C 412 196 401 203 392 203 C 382 202 373 194 369 183 Z", "white", 1.45)
shape("M 443 182 C 454 167 477 166 491 176 C 487 190 478 201 466 202 C 456 202 448 194 443 182 Z", "white", 1.45)
oval(395, 185, 10.1, 15.2)
oval(465, 184, 10.8, 15.5)
shape("M 383 176 C 393 172 401 172 411 176 L 410 179 C 401 177 391 177 383 180 Z", "black", 0)
shape("M 453 176 C 462 170 472 171 482 174 L 480 177 C 471 176 463 175 453 179 Z", "black", 0)
oval(392, 180.5, 4.1, 5.0, "white")
oval(462, 179.5, 4.35, 5.0, "white")
oval(399, 192.8, 2.8, 2.15, "white")
oval(470, 191.8, 2.7, 2.1, "white")
oval(391, 195, 1.1, 1.1, "white")
oval(461, 194, 1.1, 1.1, "white")
tapered("M 364 177 Q 369 179 372 180 C 385 166 406 167 417 181 C 407 174 393 172 381 178 Q 375 181 370 187 Z")
tapered("M 445 181 C 454 166 477 164 489 173 Q 493 172 497 169 C 496 174 493 178 488 181 C 480 171 456 172 445 181 Z")
line("M 374 174 Q 370 173 369 169", 1.2)
line("M 485 170 Q 489 167 489 164", 1.15)
line("M 381 206 Q 390 208 399 206", .85)
line("M 461 205 Q 473 205 480 201", .85)
for x, y in [(374, 214), (379, 215), (384, 216), (484, 211), (489, 210), (494, 209)]:
    line(f"M {x} {y} L {x-2} {y+4}", .85)
tapered("M 426 228 C 433 230 441 233 452 227 C 447 236 440 239 434 236 Q 430 234 426 228 Z")
shape("M 431 231 Q 442 234 448 230 Q 442 235 434 234 Z", "white", 0)
line("M 436 242 Q 440 243 444 241", 1)

layer("headset", "Angular hair clamps, earpiece and a narrow microphone boom.",
      "earpiece 527 177", "mic 472 229")
shape("M 342 82 L 326 73 L 307 104 L 321 120 L 337 112 L 351 91 Z", "black", 2.4)
shape("M 326 79 L 313 103 L 320 112 L 331 91 Z", "white", 0)
shape("M 335 85 L 329 97 L 335 101 L 342 89 Z", "white", .8)
line("M 320 117 L 314 129 L 321 137 L 330 123", 2.5)
shape("M 504 83 L 524 69 L 550 91 L 550 105 L 534 120 L 521 112 Z", "black", 2.7)
shape("M 524 75 L 544 92 L 544 101 L 538 106 L 533 97 L 518 83 Z", "white", .7)
shape("M 520 90 L 533 103 L 531 110 L 521 106 L 514 96 Z", "white", .9)
shape("M 524 149 L 539 154 L 546 171 L 543 194 L 531 206 L 517 202 L 513 186 L 516 164 Z", "black", 2.6)
shape("M 525 155 L 535 159 L 541 173 L 539 190 L 533 196 L 523 192 L 520 183 L 521 169 Z", "white", 0)
shape("M 526 163 L 533 164 L 537 174 L 535 187 L 530 190 L 524 185 L 524 171 Z", "black", 0)
shape("M 529 169 L 533 172 L 532 183 L 529 184 L 528 181 Z", "white", 0)
line("M 534 199 C 526 217 509 228 483 230", 3)
shape("M 482 225 L 469 224 Q 464 225 464 229 Q 464 233 469 234 L 482 233 Q 486 229 482 225 Z", "black", 1)
shape("M 468 227 L 474 227 L 473 230 L 468 230 Z", "white", 0)

layer("detail-ink", "Short hatching follows the form and suggests shadows at the joins.")
for x, y in [(366, 318), (372, 314), (377, 311), (469, 316), (474, 320), (480, 323),
             (493, 247), (489, 250), (485, 253), (367, 228), (370, 232), (373, 235),
             (304, 359), (305, 365), (306, 371), (550, 367), (554, 369), (558, 371)]:
    line(f"M {x} {y} L {x-4} {y+5}", .76)


def span_rows(mask):
    data = mask.resize((W, H), Image.Resampling.NEAREST).tobytes()
    last = b""
    top = 0
    blank = bytes(W)
    for y in range(H + 1):
        row = data[y*W:(y+1)*W] or blank
        if row != last:
            if any(last):
                spans = " ".join(f"x[{m.start()},{m.end()})" for m in re.finditer(b"\xff+", last))
                yield f"y[{top},{y})  {spans}"
            top = y
            last = row


def write_spans(output, *, opaque=False):
    lines = [
        f"canvas {W} {H}",
        "# Hatsune Miku in concert gear, with wind-swept twin tails.",
    ]
    black_layers = layers
    if not opaque:
        # Reproduce the legacy export's cutouts under every later paper stencil.
        black_layers = {}
        above = Image.new("L", size)
        for name in reversed(layers):
            black_layers[name] = ImageChops.subtract(layers[name], above)
            above = ImageChops.lighter(above, paper_layers[name])
    for name in layers:
        lines.extend(("", f"layer {name}"))
        note, marks = metadata[name]
        lines.append(f"# {note}")
        lines.extend(f"mark {mark}" for mark in marks)
        lines.extend(span_rows(black_layers[name]))
        if opaque:
            white = ImageChops.subtract(paper_layers[name], layers[name])
            lines.extend(f"white {row}" for row in span_rows(white))
    output.write_text("\n".join(lines) + "\n", encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--opaque", action="store_true", help="Export opaque fills and retain covered ink")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    filename = "draft-opaque.spans" if args.opaque else "draft.spans"
    write_spans(args.output or Path(__file__).with_name(filename), opaque=args.opaque)
