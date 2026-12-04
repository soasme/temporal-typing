---- MODULE RingBuffer ----
EXTENDS Integers, Sequences
CONSTANT capacity
VARIABLES buf, head, size

Items == [i \in 1..size |-> buf[((head + i - 1) % capacity) + 1]]
Queue == INSTANCE BoundedQueue WITH capacity <- capacity, items <- Items

THEOREM Spec => Queue!Spec
====