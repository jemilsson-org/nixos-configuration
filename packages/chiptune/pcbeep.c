/* pcbeep: drive the Realtek ALC287 PC-beep generator from stdin.
 *
 * Reads "FREQ_HZ DURATION_MS" lines (FREQ 0 = rest) and emits HDA verbs on
 * /dev/snd/hwC0D0: open the beep passthrough by writing COEF index 0x36 on
 * NID 0x20 to 0x3717, set the beep divider on NID 0x01 (verb 0x70a,
 * freq = 12000/N), and restore the original COEF on every exit path.
 * Needs CAP_SYS_RAWIO only for the open, so immediately afterwards the
 * capability sets (permitted, effective, inheritable) are cleared via
 * capset(2) with no way to regain them.
 *
 * --dry-run prints the verb words as hex, one per line, and touches no device.
 */
#include <errno.h>
#include <fcntl.h>
#include <grp.h>
#include <linux/capability.h>
#include <poll.h>
#include <signal.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/prctl.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>

#define DEV_PATH "/dev/snd/hwC0D0"
#define HDA_IOCTL_VERB_WRITE 0xC0084811
#define NID_CODEC 0x01
#define NID_BEEP 0x20
#define VERB_SET_BEEP 0x70a
#define VERB_SET_COEF_INDEX 0x500
#define VERB_SET_PROC_COEF 0x400
#define VERB_GET_PROC_COEF 0xc00
#define COEF_INDEX_BEEP 0x36
#define COEF_BEEP_OPEN 0x3717

#define MAX_EVENTS 100000
#define MIN_FREQ 47
#define MAX_FREQ 12000
#define MAX_DURATION_MS 10000
#define DIVIDER_MAX 255

static volatile sig_atomic_t interrupted;

static void on_signal(int sig)
{
    (void)sig;
    interrupted = 1;
}

/* getline() buffer, freed on the die() exit path so no input is ever leaked. */
static char *line;

static void die(const char *fmt, ...)
{
    va_list ap;

    va_start(ap, fmt);
    fputs("pcbeep: ", stderr);
    vfprintf(stderr, fmt, ap);
    fputc('\n', stderr);
    va_end(ap);
    free(line);
    exit(1);
}

static uint32_t verb_word(uint32_t nid, uint32_t verb, uint32_t param)
{
    return (nid << 24) | (verb << 8) | param;
}

struct event {
    unsigned freq;
    unsigned duration_ms;
};

/* --- verb transport ----------------------------------------------------- */

static int verb_fd = -1;
static int dry_run;
static uint32_t saved_coef;
static int coef_open;
static unsigned last_divider;

static uint32_t hda_verb(uint32_t nid, uint32_t verb, uint32_t param)
{
    uint32_t word = verb_word(nid, verb, param);
    uint32_t buf[2] = { word, 0 };
    int r;

    if (dry_run) {
        printf("%08x\n", word);
        return 0x37d7;  /* fake GET_PROC_COEF read value */
    }
    do {
        r = ioctl(verb_fd, HDA_IOCTL_VERB_WRITE, buf);
    } while (r < 0 && errno == EINTR);
    if (r < 0)
        die("verb %08x failed: %s", word, strerror(errno));
    return buf[1];
}

static void set_coef_index(void)
{
    hda_verb(NID_BEEP, VERB_SET_COEF_INDEX, COEF_INDEX_BEEP);
}

static uint32_t read_coef(void)
{
    set_coef_index();
    return hda_verb(NID_BEEP, VERB_GET_PROC_COEF, 0);
}

static void write_coef(uint32_t val)
{
    set_coef_index();
    hda_verb(NID_BEEP, VERB_SET_PROC_COEF, val);
}

static void set_beep(unsigned freq)
{
    unsigned divider = 0;

    if (freq > 0) {
        divider = (12000u + freq / 2) / freq;
        if (divider < 1)
            divider = 1;
        if (divider > DIVIDER_MAX)
            divider = DIVIDER_MAX;
    }
    if (divider == last_divider)
        return;
    last_divider = divider;
    hda_verb(NID_CODEC, VERB_SET_BEEP, divider);
}

static void restore(void)
{
    if (!coef_open)
        return;
    set_beep(0);
    write_coef(saved_coef);
    coef_open = 0;
}

/* --- setup -------------------------------------------------------------- */

static void drop_capabilities(void)
{
    struct __user_cap_header_struct hdr = { _LINUX_CAPABILITY_VERSION_3, 0 };
    struct __user_cap_data_struct data[2] = { { 0 } };

    /* Clear permitted, effective and inheritable sets: with all three zero
     * the process cannot regain any capability, and PR_SET_KEEPCAPS 0 also
     * strips them from any future setuid transitions. */
    if (prctl(PR_SET_KEEPCAPS, 0, 0, 0, 0) < 0)
        die("prctl: %s", strerror(errno));
    if (syscall(SYS_capset, &hdr, data) < 0)
        die("capset: %s", strerror(errno));
}

static int open_device(void)
{
    int fd;

    do {
        fd = open(DEV_PATH, O_RDWR);
    } while (fd < 0 && errno == EINTR);
    if (fd < 0)
        die("open %s: %s", DEV_PATH, strerror(errno));
    drop_capabilities();
    return fd;
}

/* --- input -------------------------------------------------------------- */

static void parse_line(const char *line, unsigned lineno, struct event *ev)
{
    char *end;
    long freq, dur;

    errno = 0;
    freq = strtol(line, &end, 10);
    if (end == line || errno || (*end != ' ' && *end != '\t'))
        die("line %u: expected \"FREQ_HZ DURATION_MS\"", lineno);
    while (*end == ' ' || *end == '\t')
        end++;
    char *num = end;

    errno = 0;
    dur = strtol(end, &end, 10);
    if (end == num || errno || (*end != '\0' && *end != '\n' && *end != '\r'))
        die("line %u: expected \"FREQ_HZ DURATION_MS\"", lineno);
    if (freq != 0 && (freq < MIN_FREQ || freq > MAX_FREQ))
        die("line %u: frequency %ld out of range (%d..%d, or 0 for rest)",
            lineno, freq, MIN_FREQ, MAX_FREQ);
    if (dur < 1 || dur > MAX_DURATION_MS)
        die("line %u: duration %ld ms out of range (1..%d)",
            lineno, dur, MAX_DURATION_MS);
    ev->freq = (unsigned)freq;
    ev->duration_ms = (unsigned)dur;
}

/* --- playback ----------------------------------------------------------- */

static void sleep_ms(unsigned ms)
{
    struct timespec start, now;
    unsigned elapsed = 0;

    if (clock_gettime(CLOCK_MONOTONIC, &start) < 0)
        die("clock_gettime: %s", strerror(errno));
    while (!interrupted) {
        if (clock_nanosleep(CLOCK_MONOTONIC, 0,
                            &(struct timespec){ ms / 1000, (long)(ms % 1000) * 1000000L },
                            NULL) == 0)
            return;
        if (errno != EINTR)
            die("clock_nanosleep: %s", strerror(errno));
        if (clock_gettime(CLOCK_MONOTONIC, &now) < 0)
            die("clock_gettime: %s", strerror(errno));
        elapsed = (now.tv_sec - start.tv_sec) * 1000u
                  + (now.tv_nsec - start.tv_nsec) / 1000000;
        if (elapsed >= ms)
            return;
        ms -= elapsed;
    }
}

int main(int argc, char **argv)
{
    struct sigaction sa = { .sa_handler = on_signal };
    static struct event events[MAX_EVENTS];
    size_t n = 0, i;
    unsigned lineno = 0;
    size_t cap = 0;
    ssize_t len;

    if (argc == 2 && strcmp(argv[1], "--dry-run") == 0) {
        dry_run = 1;
    } else if (argc != 1) {
        fprintf(stderr, "usage: pcbeep [--dry-run]  < FREQ_HZ DURATION_MS lines\n");
        return 2;
    }

    while ((len = getline(&line, &cap, stdin)) >= 0) {
        lineno++;
        if (len == 0)
            continue;
        if (lineno > MAX_EVENTS)
            die("more than %d events", MAX_EVENTS);
        parse_line(line, lineno, &events[n]);
        n++;
    }
    if (ferror(stdin))
        die("read stdin: %s", strerror(errno));
    free(line);

    sigemptyset(&sa.sa_mask);
    sigaction(SIGINT, &sa, NULL);
    sigaction(SIGTERM, &sa, NULL);
    signal(SIGPIPE, SIG_IGN);

    if (dry_run) {
        set_coef_index(); /* read_coef() prints this before the fake GET */
        saved_coef = hda_verb(NID_BEEP, VERB_GET_PROC_COEF, 0); /* fake read */
        write_coef(COEF_BEEP_OPEN);
        coef_open = 1;
        for (i = 0; i < n; i++) {
            set_beep(events[i].freq);
            if (events[i].freq > 0) {
                set_beep(0);
                last_divider = ~0u;
            }
        }
        restore();
        return 0;
    }

    verb_fd = open_device();
    saved_coef = read_coef();
    write_coef(COEF_BEEP_OPEN);
    coef_open = 1;
    atexit(restore);

    for (i = 0; i < n && !interrupted; i++) {
        set_beep(events[i].freq);
        sleep_ms(events[i].duration_ms);
        /* Silence between events so a following equal note retriggers. */
        if (events[i].freq > 0) {
            set_beep(0);
            last_divider = ~0u;
        }
    }
    restore();
    if (interrupted)
        return 130;
    return 0;
}
