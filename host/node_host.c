void host_init(int argc, char **argv);
#define main node_main
#include "../fw/node.c"
#undef main
int main(int argc, char **argv) { host_init(argc, argv); return node_main(); }
