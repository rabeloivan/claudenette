/* Independently implemented contract campaigns informed by the four Francinette
* suites. No upstream runtime/UI or allocator-size assumptions are used.
* Credited in the README's Acknowledgments. */
#include <ctype.h>
#include <limits.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include "../free_tracker.h"
#ifndef PISCINE
# include "refs/libft_ref.h"
#else
# if KIND == 7

int				FT(char *s);
# elif KIND == 10

int				FT(char *s1, char *s2, unsigned int n);
# elif KIND == 11 || KIND == 12

unsigned int	FT(char *dest, char *src, unsigned int size);
# elif KIND == 37 || KIND == 39 || KIND == 40

char			*FT(char *dest, char *src);
# elif KIND == 38 || KIND == 41

char			*FT(char *dest, char *src, unsigned int n);
# elif KIND == 42

int				FT(char *s1, char *s2);
# endif
#endif

static size_t			g_length;
static size_t			g_offset;
static int				g_layout;
#define CHECK(want, got, what) \
	do \
	{ \
		long long w_ = (long long)(want); \
		long long g_ = (long long)(got); \
		if (w_ != g_) \
		{ \
			printf("%s: expected %lld, got %lld", what, w_, g_); \
			return 1; \
		} \
	} while (0)
#define CHECK_TRUE(condition, what) \
	do \
	{ \
		if (!(condition)) \
		{ \
			printf("%s: expected yes, got no", what); \
			return 1; \
		} \
	} while (0)
#define CHECK_BYTES(want, got, n, what) \
	do \
	{ \
		if (bytes_differ(want, got, n, 0, what ":")) \
			return 1; \
	} while (0)
/* A whole guarded page: positions are told relative to the buffer the
* student's function received, never to the page around it. */
#define CHECK_REGION(want, r) \
	do \
	{ \
		if (bytes_differ(want, (r).map + (r).page, (r).page, \
				(size_t)((r).data - (r).map) - (r).page, "destination")) \
			return 1; \
	} while (0)
#define UNUSED __attribute__((unused))

static UNUSED int	signof(int n)
{
	return ((n > 0) - (n < 0));
}

static UNUSED int	bytes_differ(
	const void *want, const void *got, size_t n, size_t start, const char *what)
{
	const unsigned char	*a = want, *b = got;

	for (size_t i = 0; i < n; i++)
	{
		if (a[i] != b[i])
		{
			printf("%s byte %lld: expected 0x%02X, got 0x%02X", what,
				(long long)i - (long long)start, a[i], b[i]);
			return (1);
		}
	}
	return (0);
}
struct s_region
{
	unsigned char	*map;
	unsigned char	*data;
	size_t			page;
};

static UNUSED struct s_region	region(size_t size)
{
	struct s_region	r;
	size_t			unit = (size_t)sysconf(_SC_PAGESIZE);

	r.page = ((size + g_offset) / unit + 1) * unit;
	r.map = mmap(NULL, 3 * r.page, PROT_NONE, MAP_PRIVATE | MAP_ANON, -1, 0);
	if (r.map == MAP_FAILED || size + g_offset >= r.page
		|| mprotect(r.map + r.page, r.page, PROT_READ | PROT_WRITE))
	{
		write(1, "guard page setup failed", 23);
		exit(2);
	}
	unsigned char	*start = r.map + r.page;
	memset(start, 0x5a, r.page);
	r.data = g_layout == 1 ? start + r.page - size : start + g_offset;
	return (r);
}

static UNUSED void	readonly(struct s_region r)
{
	if (mprotect(r.map + r.page, r.page, PROT_READ))
		exit(2);
}

static UNUSED void	writable(struct s_region r)
{
	if (mprotect(r.map + r.page, r.page, PROT_READ | PROT_WRITE))
		exit(2);
}

static UNUSED void	release_region(struct s_region r)
{
	munmap(r.map, 3 * r.page);
}

static UNUSED void	search_position(
	const char *base, const char *match, size_t n)
{
	if (!match)
		printf("NULL");
	else if ((uintptr_t)match >= (uintptr_t)base
		&& (uintptr_t)match - (uintptr_t)base <= n)
		printf("offset %zu", (size_t)((uintptr_t)match - (uintptr_t)base));
	else
		printf("pointer outside string");
}

static UNUSED char	*find_bounded(const char *h, const char *n, size_t limit)
{
	if (!*n)
		return ((char *)h);
	for (size_t i = 0; i < limit && h[i]; i++)
	{
		size_t	j = 0;
		while (j < limit - i && n[j] && h[i + j] && h[i + j] == n[j])
			j++;
		if (!n[j])
			return ((char *)h + i);
	}
	return (NULL);
}

#if (KIND >= 1 && KIND <= 14) || (KIND >= 37 && KIND <= 42)
# if KIND >= 1 && KIND <= 4

static int	large_campaign(void)
{
	size_t			n = g_length;
	struct s_region	a = region(n), b = region(n);

	for (size_t i = 0; i < n; i++)
		a.data[i] = (unsigned char)(i * 37);
	readonly(a);
#  if KIND == 1
	CHECK_TRUE(FT(b.data, 0x180, n) == b.data, "large fill destination");
#  elif KIND == 2
	FT(b.data, n);
#  else
	CHECK_TRUE(FT(b.data, a.data, n) == b.data, "large copy destination");
#  endif
	for (size_t i = 0; i < n; i++)
	{
#  if KIND == 1
		int	want = 0x80;
#  elif KIND == 2
		int	want = 0;
#  else
		int	want = (unsigned char)(i * 37);
#  endif
		if (b.data[i] != want)
		{
			printf("byte %zu: expected 0x%02X, got 0x%02X", i, want,
				b.data[i]);
			return (1);
		}
	}
	release_region(a);
	release_region(b);
	return (0);
}
# endif

static int	campaign(void)
{
# if KIND >= 1 && KIND <= 4
	if (g_layout == 2)
		return (large_campaign());
# endif
	size_t			n = g_length;
	struct s_region	a = region(KIND <= 6 ? (n ? n : 1) : n + 1);
	size_t			source_offset = g_offset;

	g_offset = (g_offset * 7 + 3) % 32;
	struct s_region	b = region(KIND <= 6 ? (n ? n : 1) : n + 40);
	g_offset = source_offset;
	unsigned char	*src = a.data, *dst = b.data;
	unsigned char	expected[131072];
	if (b.page > sizeof(expected))
	{
		puts("unsupported page size");
		return (2);
	}
	uint32_t		state = 0x42c0ffeeu;
	for (size_t i = 0; i < n; i++)
	{
		state = state * 1664525u + 1013904223u;
		src[i] = (unsigned char)(1 + state % 255);
		if (KIND <= 6)
			src[i] = (unsigned char)(i % 17 ? state >> 24 : 0);
	}
	if (KIND > 6)
		src[n] = 0;
	memcpy(expected, b.map + b.page, b.page);
	size_t			at = (size_t)(dst - (b.map + b.page));
	(void)at;
	(void)expected;
	(void)dst;
# if KIND == 1 || KIND == 2
	int				fills[] = {0, 65, 128, 255, 256, 300, -1};
	for (size_t c = 0; c < sizeof(fills) / sizeof(*fills); c++)
	{
		memset(b.map + b.page, 0x5a, b.page);
		memset(expected, 0x5a, b.page);
#  if KIND == 1
		memset(expected + at, fills[c], n);
		CHECK_TRUE(FT(dst, fills[c], n) == dst, "returned destination");
#  else
		memset(expected + at, 0, n);
		FT(dst, n);
#  endif
		CHECK_REGION(expected, b);
	}
# elif KIND == 3
	readonly(a);
	memcpy(expected + at, src, n);
	CHECK_TRUE(FT(dst, src, n) == dst, "returned destination");
	CHECK_REGION(expected, b);
# elif KIND == 4
	/* Both overlap directions, same address and zero length, at every shift. */
	unsigned char	actual[131072];
	unsigned char	model[131072];
	for (size_t shift = 0; shift < 33; shift++)
	{
		for (int direction = 0; direction < 2; direction++)
		{
			for (size_t i = 0; i < sizeof(actual); i++)
				actual[i] = (unsigned char)(i * 37);
			memcpy(model, actual, sizeof(actual));
			size_t	d = 64 + g_offset + (direction ? shift : 0),
				s = 64 + g_offset + (direction ? 0 : shift);
			memmove(model + d, model + s, n);
			CHECK_TRUE(FT(actual + d, actual + s, n) == actual + d,
				"overlap return pointer");
			CHECK_BYTES(model, actual, sizeof(model),
				"overlap and surrounding bytes");
		}
	}
	readonly(a);
	memcpy(expected + at, src, n);
	CHECK_TRUE(FT(dst, src, n) == dst, "non-overlap return pointer");
	CHECK_REGION(expected, b);
# elif KIND == 5
	readonly(a);
	for (int c = 0; c < 512; c++)
		CHECK_TRUE(FT(src, c, n) == memchr(src, c, n),
			"first byte match / unsigned conversion");
# elif KIND == 6
	memcpy(dst, src, n);
	readonly(a);
	readonly(b);
	CHECK(0, signof(FT(src, dst, n)), "equal byte arrays");
	if (n)
	{
		for (size_t p = 0; p < n; p += (n / 7 + 1))
		{
			writable(b);
			dst[p] ^= 0x80;
			readonly(b);
			CHECK(signof(memcmp(src, dst, n)), signof(FT(src, dst, n)),
				"unsigned byte comparison");
			CHECK(signof(memcmp(dst, src, n)), signof(FT(dst, src, n)),
				"reverse unsigned comparison");
			writable(b);
			dst[p] ^= 0x80;
			readonly(b);
		}
	}
	writable(b);
	dst[0] ^= 1;
	readonly(b);
	CHECK(0, FT(src, dst, 0), "zero count ignores differing bytes");
# elif KIND == 7
	readonly(a);
	CHECK(n, FT((char *)src), "length including high bytes and alignment");
# elif KIND == 8 || KIND == 9
	readonly(a);
	for (int index = 0; index < 1026; index++)
	{
		int				c = index < 512 ? index :
			index < 1024 ? 511 - index :
			index == 1024 ? INT_MIN :
			INT_MAX;
		char			*got = FT((char *)src, c), *want;
#  if KIND == 8
		want = strchr((char *)src, c);
#  else
		want = strrchr((char *)src, c);
#  endif
		if (got != want)
		{
			printf("c=%d byte=0x%02x; expected ", c, (unsigned char)c);
			search_position((char *)src, want, n);
			printf(", got ");
			search_position((char *)src, got, n);
			return (1);
		}
	}
# elif KIND == 10
	memcpy(dst, src, n + 1);
	readonly(a);
	readonly(b);
	size_t			counts[] = {0, n, n + 1, SIZE_MAX};
	for (size_t k = 0; k < 4; k++)
	{
		CHECK(0, signof(FT((char *)src, (char *)dst, counts[k])),
			"equal strings stop at NUL");
		if (n)
		{
			writable(b);
			dst[n / 2] ^= 0x80;
			if (!dst[n / 2])
				dst[n / 2] = 1;
			readonly(b);
			CHECK(signof(strncmp((char *)src, (char *)dst, counts[k])),
				signof(FT((char *)src, (char *)dst, counts[k])),
				"unsigned comparison / count boundary");
			writable(b);
			dst[n / 2] = src[n / 2];
			readonly(b);
		}
	}
	struct s_region	left = region(n ? n : 1), right = region(n ? n : 1);
	memset(left.data, 'a', n ? n : 1);
	memset(right.data, 'a', n ? n : 1);
	readonly(left);
	readonly(right);
	CHECK(0, FT((char *)left.data, (char *)right.data, n),
		"bounded arrays without a NUL terminator");
	release_region(left);
	release_region(right);
# elif KIND == 11 || KIND == 12
	readonly(a);
	size_t			sizes[] = {0, 1, 2, 3, 4, 5, 11, 12, 20, n + 32};
	for (size_t k = 0; k < sizeof(sizes) / sizeof(*sizes); k++)
	{
		memset(b.map + b.page, 0x5a, b.page);
		strcpy((char *)dst, "pqrstuvwxyz");
		memcpy(expected, b.map + b.page, b.page);
		unsigned char	*want = expected + at;
		size_t			capacity = sizes[k], answer;
#  if KIND == 11
		answer = n;
		if (capacity)
		{
			size_t	copy = n < capacity - 1 ? n : capacity - 1;
			memcpy(want, src, copy);
			want[copy] = 0;
		}
#  else
		size_t			d = 0;
		while (d < capacity && want[d])
			d++;
		answer = d + n;
		if (d < capacity)
		{
			size_t	room = capacity - d - 1, copy = n < room ? n : room;
			memcpy(want + d, src, copy);
			want[d + copy] = 0;
		}
#  endif
		CHECK(answer, FT((char *)dst, (char *)src, capacity),
			"attempted length including truncation");
		CHECK_REGION(expected, b);
	}
#  if KIND == 12
	struct s_region	unterm = region(n ? n : 1);
	memset(unterm.data, 'A', n ? n : 1);
	readonly(unterm);
	CHECK(n + 3, FT((char *)unterm.data, "abc", n),
		"unterminated destination: bounded read and no write");
	release_region(unterm);
#  endif
# elif KIND == 13
	readonly(a);
	char			needle[8];
	size_t			take = n - n / 2 < 3 ? n - n / 2 : 3;
	memcpy(needle, src + n / 2, take);
	needle[take] = 0;
	/* Clamp extraction for n=1/2 so no byte beyond the source is accessed. */
	take = n - n / 2 < take ? n - n / 2 : take;
	needle[take] = 0;
	const char		*needles[] = {"", needle, "XYZXYZ", "MZIRIBMZP"};
	size_t			limits[] = {0, n / 2, n, n + 1, SIZE_MAX};
	for (size_t j = 0; j < 4; j++)
		for (size_t k = 0; k < 5; k++)
			CHECK_TRUE(FT((char *)src, needles[j], limits[k])
				== find_bounded((char *)src, needles[j], limits[k]),
				"bounded first match / empty needle / stop at NUL");
# elif KIND == 14
	readonly(a);
	h_alloc_begin(-1);
	char			*copy = FT((char *)src);
	h_alloc_stop();
	CHECK_TRUE(copy != NULL, "allocated duplicate");
	CHECK_TRUE(h_alloc_owned(copy), "caller-owned duplicate");
	CHECK_BYTES(src, copy, n + 1, "duplicate including NUL");
	free(copy);
	CHECK(0, h_alloc_live(), "no hidden allocations");
# elif KIND == 37
	readonly(a);
	memcpy(expected + at, src, n + 1);
	CHECK_TRUE(FT((char *)dst, (char *)src) == (char *)dst,
		"returned destination");
	CHECK_REGION(expected, b);
# elif KIND == 38 || KIND == 41
	readonly(a);
	size_t			counts[] = {0, 1, n / 2, n, n + 1, n + 16};
	for (size_t k = 0; k < sizeof(counts) / sizeof(*counts); k++)
	{
		memset(b.map + b.page, 0x5a, b.page);
#  if KIND == 41
		strcpy((char *)dst, "abcde");
#  endif
		memcpy(expected, b.map + b.page, b.page);
#  if KIND == 38
		strncpy((char *)expected + at, (char *)src, counts[k]);
#  else
		strncat((char *)expected + at, (char *)src, counts[k]);
#  endif
		CHECK_TRUE(FT((char *)dst, (char *)src, (unsigned)counts[k])
			== (char *)dst,
			"returned destination");
		CHECK_REGION(expected, b);
	}
# elif KIND == 39
	readonly(a);
	strcpy((char *)dst, "abcde");
	memcpy(expected, b.map + b.page, b.page);
	strcat((char *)expected + at, (char *)src);
	CHECK_TRUE(FT((char *)dst, (char *)src) == (char *)dst,
		"returned destination");
	CHECK_REGION(expected, b);
# elif KIND == 40
	readonly(a);
	char			needle[8];
	size_t			take = n - n / 2 < 3 ? n - n / 2 : 3;
	memcpy(needle, src + n / 2, take);
	needle[take] = 0;
	char			empty[] = "", missing[] = "XYZXYZ";
	char			*needles[] = {empty, needle, missing};
	for (size_t k = 0; k < 3; k++)
		CHECK_TRUE(FT((char *)src, needles[k])
			== strstr((char *)src, needles[k]),
			"first match / empty needle / protected string boundary");
# elif KIND == 42
	memcpy(dst, src, n + 1);
	readonly(a);
	CHECK(0, signof(FT((char *)src, (char *)dst)), "equal strings");
	if (n)
	{
		dst[n / 2] ^= 0x80;
		if (!dst[n / 2])
			dst[n / 2] = 1;
		CHECK(signof(strcmp((char *)src, (char *)dst)),
			signof(FT((char *)src, (char *)dst)),
			"unsigned character comparison");
		CHECK(signof(strcmp((char *)dst, (char *)src)),
			signof(FT((char *)dst, (char *)src)), "reverse comparison");
	}
# endif
	release_region(a);
	release_region(b);
	h_check_redzones();
	return (0);
}
#elif KIND == 15 || KIND == 16

static unsigned int		g_calls;
static char				*g_original;
static int				g_bad_callback;

static char	transform(unsigned int i, char c)
{
	if (i != g_calls || c != g_original[i])
		g_bad_callback = 1;
	g_calls++;
	/* Embedded NUL results must not prevent later callbacks. */
	if (g_layout == 1)
		return (i % 3 == 0 ? 0 : (char)(c + i));
	if (g_layout == 2)
		return ('0');
	return ((char)(c + i));
}

static UNUSED void	transform_at(unsigned int i, char *c)
{
	if (c != g_original + i)
		g_bad_callback = 1;
	*c = transform(i, *c);
}

static int	campaign(void)
{
	char	source[2048];
	char	snapshot[2048];
	char	wanted[2048];

	for (size_t i = 0; i < g_length; i++)
		source[i] = (char)('a' + i % 26);
	source[g_length] = 0;
	memcpy(snapshot, source, g_length + 1);
	g_original = source;
	for (size_t i = 0; i < g_length; i++)
	{
		if (g_layout == 1)
			wanted[i] = (i % 3 == 0 ? 0 : (char)(source[i] + i));
		else if (g_layout == 2)
			wanted[i] = '0';
		else
			wanted[i] = (char)(source[i] + i);
	}
	wanted[g_length] = 0;
# if KIND == 15
	h_alloc_begin(-1);
	char	*result = FT(source, transform);
	h_alloc_stop();
	CHECK_TRUE(result != NULL, "mapped string");
	CHECK_TRUE(h_alloc_owned(result), "independent mapped string");
	CHECK_BYTES(snapshot, source, g_length + 1, "source preserved");
	CHECK_BYTES(wanted, result, g_length + 1,
		"mapped bytes including embedded NUL");
	free(result);
	CHECK(0, h_alloc_live(), "mapped string ownership");
# else
	FT(source, transform_at);
	CHECK_BYTES(wanted, source, g_length + 1,
		"characters modified at original addresses");
# endif
	CHECK(g_length, g_calls, "one callback per original character");
	CHECK_TRUE(!g_bad_callback, "callback order/index/address");
	h_check_redzones();
	return (0);
}
#elif KIND >= 17 && KIND <= 25

static size_t			g_calls;
static int				g_bad_callback;
static t_list			*g_nodes[1024];
static int				g_values[1024];
static unsigned char	g_disposed[1024];

static UNUSED void	visit(void *p)
{
	if (g_calls >= g_length || p != g_nodes[g_calls]->content)
		g_bad_callback = 1;
	if (p)
		(*(int *)p)++;
	g_calls++;
}

static UNUSED void	dispose(void *p)
{
	/* Clear may release successors first. The subject specifies every
	* content exactly once, not a callback order. NULL contents can repeat. */
	size_t	limit = KIND == 22 ? (g_length ? 1 : 0) : g_length;
	size_t	i = 0;

	while (i < limit
		&& (g_disposed[i]
			|| p != (g_layout == 1 && i % 3 == 0 ? NULL : &g_values[i])))
		i++;
	if (i == limit)
		g_bad_callback = 1;
	else
		g_disposed[i] = 1;
	g_calls++;
}

static UNUSED void	*map_content(void *p)
{
	if (g_calls >= g_length || p != g_nodes[g_calls]->content)
		g_bad_callback = 1;
	g_calls++;
	int	*copy = malloc(sizeof(*copy));
	if (copy)
		*copy = p ? *(int *)p + 10 : 10;
	return (copy);
}

static int	campaign(void)
{
	h_alloc_begin(-1);
	for (size_t i = 0; i < g_length; i++)
	{
		g_values[i] = (int)i;
		g_nodes[i] = malloc(sizeof(t_list));
		if (!g_nodes[i])
			return (2);
		g_nodes[i]->content = g_layout == 1 && i % 3 == 0 ? NULL : &g_values[i];
		g_nodes[i]->next = NULL;
		if (i)
			g_nodes[i - 1]->next = g_nodes[i];
	}
	t_list	*head = g_length ? g_nodes[0] : NULL;
	(void)head;
# if KIND == 17
	t_list	*node = FT(g_length ? &g_values[0] : NULL);
	CHECK_TRUE(node != NULL, "new node");
	CHECK_TRUE(node->content == (g_length ? &g_values[0] : NULL),
		"exact opaque content pointer");
	CHECK_TRUE(node->next == NULL, "next initialized");
	free(node);
# elif KIND == 18 || KIND == 19
	t_list	*node = malloc(sizeof(*node));
	if (!node)
		return (2);
	node->content = NULL;
	node->next = NULL;
#  if KIND == 18
	FT(&head, node);
	CHECK_TRUE(head == node, "new head pointer");
	CHECK_TRUE(node->next == (g_length ? g_nodes[0] : NULL),
		"original list attached unchanged");
#  else
	t_list	*chain = malloc(sizeof(*chain));
	if (!chain)
		return (2);
	chain->content = &g_values[0];
	chain->next = NULL;
	node->next = chain;
	FT(&head, node);
	CHECK_TRUE(head == (g_length ? g_nodes[0] : node), "head preserved");
	CHECK_TRUE(!g_length || g_nodes[g_length - 1]->next == node,
		"new chain appended");
	CHECK_TRUE(node->next == chain && chain->next == NULL,
		"new chain preserved");
	free(chain);
	if (g_length)
		g_nodes[g_length - 1]->next = NULL;
#  endif
	free(node);
# elif KIND == 20
	CHECK(g_length, FT(head), "unsigned list size");
# elif KIND == 21
	CHECK_TRUE(FT(head) == (g_length ? g_nodes[g_length - 1] : NULL),
		"exact final node pointer");
# elif KIND == 22
	if (g_length)
	{
		FT(g_nodes[0], dispose);
		CHECK_TRUE(!h_alloc_owned(g_nodes[0]), "only selected node freed");
		CHECK(1, g_calls, "one delete callback");
		for (size_t i = 1; i < g_length; i++)
			CHECK_TRUE(h_alloc_owned(g_nodes[i]), "following nodes retained");
		g_nodes[0] = NULL;
	}
# elif KIND == 23
	FT(&head, dispose);
	CHECK_TRUE(head == NULL, "head reset");
	CHECK(g_length, g_calls, "delete callback count");
	for (size_t i = 0; i < g_length; i++)
		CHECK_TRUE(!h_alloc_owned(g_nodes[i]), "every original node freed");
# elif KIND == 24
	FT(head, visit);
	CHECK(g_length, g_calls, "callback count");
	for (size_t i = 0; i < g_length; i++)
		CHECK(i + (g_nodes[i]->content != NULL), g_values[i],
			"callback updated original content");
# elif KIND == 25
	/* Mapping must not mutate source content: use a non-mutating adapter. */
	t_list	*mapped = FT(head, map_content, free), *walk = mapped;
	CHECK(g_length, g_calls, "mapping callback count");
	for (size_t i = 0; i < g_length; i++)
	{
		CHECK_TRUE(walk != NULL, "mapped length");
		CHECK_TRUE(h_alloc_owned(walk), "owned result node");
		for (size_t j = 0; j < g_length; j++)
			CHECK_TRUE(walk != g_nodes[j], "independent result nodes");
		CHECK_TRUE(h_alloc_owned(walk->content), "callback result retained");
		CHECK(g_nodes[i]->content ? (int)i + 10 : 10, *(int *)walk->content,
			"exact mapped value");
		t_list	*next = walk->next;
		free(walk->content);
		free(walk);
		walk = next;
	}
	CHECK_TRUE(walk == NULL, "mapped NULL termination");
# endif
# if KIND != 23
	for (size_t i = 0; i < g_length; i++)
	{
		if (g_nodes[i])
		{
#  if KIND == 25
			CHECK(i, g_values[i], "original content preserved");
#  endif
#  if KIND != 22
			CHECK_TRUE(g_nodes[i]->next
				== (i + 1 < g_length ? g_nodes[i + 1] : NULL),
				"source links preserved");
#  endif
			free(g_nodes[i]);
		}
	}
# endif
	CHECK_TRUE(!g_bad_callback, "callback arguments and multiplicity");
	h_alloc_stop();
	CHECK(0, h_alloc_live(), "all node ownership accounted for");
	h_check_redzones();
	return (0);
}
#elif KIND >= 26 && KIND <= 29

static int	campaign(void)
{
	FILE			*file = tmpfile();

	if (!file)
		return (2);
	int				fd = fileno(file);
	unsigned char	expected[8192];
	unsigned char	actual[8192];
	size_t			used = 0;
# if KIND == 26
	for (int c = 0; c < 256; c++)
	{
		FT((char)c, fd);
		expected[used++] = (unsigned char)c;
	}
# elif KIND == 27 || KIND == 28
	char			text[2048];
	for (size_t i = 0; i < g_length; i++)
		text[i] = (char)(1 + (i * 37) % 255);
	text[g_length] = 0;
	for (int repeat = 0; repeat < 3; repeat++)
	{
		FT(text, fd);
		memcpy(expected + used, text, g_length);
		used += g_length;
#  if KIND == 28
		expected[used++] = '\n';
#  endif
	}
# else
	int				numbers[] = {0, 1, -1, 10, -10, 10000043, -10000043,
		INT_MIN, INT_MAX};
	for (size_t i = 0; i < sizeof(numbers) / sizeof(*numbers); i++)
	{
		FT(numbers[i], fd);
		used += (size_t)sprintf((char *)expected + used, "%d", numbers[i]);
	}
# endif
	if (lseek(fd, 0, SEEK_SET) < 0)
		return (2);
	ssize_t			got = read(fd, actual, sizeof(actual));
	CHECK(used, got, "bytes written to an arbitrary descriptor");
	CHECK_BYTES(expected, actual, used,
		"binary descriptor contents / repeated calls");
	fclose(file);
	return (0);
}
#elif KIND == 43

static int	campaign(void)
{
	uint32_t	state = 0x42c0ffeeu;
	int			boundaries[] = {
		0, 1, -1, 9, -9, 10, -10, 99, -99, 100, -100, INT_MAX, INT_MIN};

	for (size_t i = 0; i < g_length + sizeof(boundaries) / sizeof(*boundaries);
		i++)
	{
		state = state * 1664525u + 1013904223u;
		int		number = i < sizeof(boundaries) / sizeof(*boundaries) ?
			boundaries[i] :
			(int)(state % 2147483648u);
		if (i >= sizeof(boundaries) / sizeof(*boundaries)
			&& (state & 0x80000000u))
			number = -number;
		char	expected[32];
		snprintf(expected, sizeof(expected), "%d", number);
		h_alloc_begin(-1);
		char	*actual = FT(number);
		h_alloc_stop();
		CHECK_TRUE(actual != NULL, "formatted integer");
		CHECK_TRUE(h_alloc_owned(actual), "owned integer string");
		CHECK_BYTES(expected, actual, strlen(expected) + 1,
			"integer digits, sign and NUL");
		free(actual);
		CHECK(0, h_alloc_live(), "integer result cleanup");
	}
	h_check_redzones();
	return (0);
}
#elif KIND == 44

static int	campaign(void)
{
	size_t	counts[] = {0, 1, 3, 37}, sizes[] = {0, 1, g_length, sizeof(long)};

	for (size_t c = 0; c < 4; c++)
	{
		for (size_t s = 0; s < 4; s++)
		{
			h_alloc_begin(-1);
			unsigned char	*result = FT(counts[c], sizes[s]);
			h_alloc_stop();
			CHECK_TRUE(result != NULL, "calloc including zero-sized requests");
			CHECK_TRUE(h_alloc_owned(result), "freeable calloc result");
			for (size_t i = 0; i < counts[c] * sizes[s]; i++)
				CHECK(0, result[i], "all allocated bytes zero");
			free(result);
			CHECK(0, h_alloc_live(), "calloc ownership");
		}
	}
	CHECK_TRUE(FT(SIZE_MAX, 2) == NULL, "multiplication overflow");
	CHECK_TRUE(FT(SIZE_MAX / 2 + 1, 2) == NULL, "wrapped multiplication");
	h_check_redzones();
	return (0);
}
#elif KIND >= 45 && KIND <= 48

static int	campaign(void)
{
	size_t			n = g_length;
	struct s_region	a = region(n + 1);
	char			*source = (char *)a.data;

	for (size_t i = 0; i < n; i++)
		source[i] = (char)(1 + (i * 37) % 255);
	source[n] = 0;
	readonly(a);
	char			wanted[4096];
# if KIND == 45
	unsigned int	starts[] = {
		0, (unsigned)n / 2, (unsigned)n, (unsigned)n + 1, UINT_MAX};
	size_t			counts[] = {0, 1, n, n + 16, SIZE_MAX};
	for (size_t i = 0; i < 5; i++)
	{
		for (size_t j = 0; j < 5; j++)
		{
			size_t	amount = starts[i] < n ? n - starts[i] : 0;
			if (amount > counts[j])
				amount = counts[j];
			if (amount)
				memcpy(wanted, source + starts[i], amount);
			wanted[amount] = 0;
			h_alloc_begin(-1);
			char	*out = FT(source, starts[i], counts[j]);
			h_alloc_stop();
			CHECK_TRUE(out != NULL, "substring allocation");
			CHECK_TRUE(h_alloc_owned(out), "freeable substring");
			CHECK_BYTES(wanted, out, amount + 1,
				"clamped substring and terminator");
			free(out);
			CHECK(0, h_alloc_live(), "substring ownership");
		}
	}
# elif KIND == 46
	const char		*second[] = {"", source, source + n / 2};
	for (size_t i = 0; i < 3; i++)
	{
		size_t	right = strlen(second[i]);
		memcpy(wanted, source, n);
		memcpy(wanted + n, second[i], right + 1);
		h_alloc_begin(-1);
		char	*out = FT(source, second[i]);
		h_alloc_stop();
		CHECK_TRUE(out != NULL, "joined allocation");
		CHECK_TRUE(h_alloc_owned(out), "independent joined string");
		CHECK_BYTES(wanted, out, n + right + 1,
			"joined bytes, aliased inputs and NUL");
		free(out);
		CHECK(0, h_alloc_live(), "join ownership");
	}
# elif KIND == 47
	struct s_region	charset = region(3);
	char			*set = (char *)charset.data;
	set[0] = n ? source[0] : 'a';
	set[1] = n ? source[n - 1] : 'b';
	set[2] = 0;
	readonly(charset);
	size_t			first = 0, last = n;
	while (first < last && strchr(set, source[first]))
		first++;
	while (last > first && strchr(set, source[last - 1]))
		last--;
	memcpy(wanted, source + first, last - first);
	wanted[last - first] = 0;
	h_alloc_begin(-1);
	char			*out = FT(source, set);
	h_alloc_stop();
	CHECK_TRUE(out != NULL, "trim allocation");
	CHECK_TRUE(h_alloc_owned(out), "independent trimmed string");
	CHECK_BYTES(wanted, out, last - first + 1,
		"trimmed edges, high bytes and preserved middle");
	free(out);
	CHECK(0, h_alloc_live(), "trim ownership");
	release_region(charset);
# else
	(void)wanted;
	char			separators[] = {0, n ? source[0] : 'a',
		n ? source[n / 2] : 'b',
		n ? source[n - 1] : 'c'};
	for (size_t c = 0; c < 4; c++)
	{
		h_alloc_begin(-1);
		char	**out = FT(source, separators[c]);
		h_alloc_stop();
		CHECK_TRUE(out != NULL, "split allocation");
		CHECK_TRUE(h_alloc_owned(out), "freeable split array");
		size_t	i = 0, word = 0;
		while (i < n)
		{
			while (i < n && source[i] == separators[c])
				i++;
			if (i == n)
				break ;
			size_t	start = i;
			while (i < n && source[i] != separators[c])
				i++;
			CHECK_TRUE(out[word] != NULL, "all split words present");
			CHECK_TRUE(h_alloc_owned(out[word]), "separately freeable word");
			CHECK_BYTES(source + start, out[word], i - start,
				"split word bytes");
			CHECK(0, out[word][i - start], "word terminator");
			word++;
		}
		CHECK_TRUE(out[word] == NULL, "array NULL terminator");
		for (size_t i = 0; i < word; i++)
			free(out[i]);
		free(out);
		CHECK(0, h_alloc_live(), "split ownership");
	}
# endif
	release_region(a);
	h_check_redzones();
	return (0);
}
#elif KIND == 49

static int	campaign(void)
{
	char	input[32];

	for (int c = 0; c <= 255; c++)
	{
		input[0] = (char)c;
		snprintf(input + 1, sizeof(input) - 1, " %d", c + 1);
		g_offset = (size_t)c;
		CHECK(atoi(input), FT(input),
			"all leading byte values / whitespace / first digit");
	}
	return (0);
}
#else
# error Unknown campaign kind
#endif

int	main(int argc, char **argv)
{
	g_length = argc > 1 ? (size_t)strtoul(argv[1], NULL, 10) : 0;
	g_offset = argc > 2 ? (size_t)strtoul(argv[2], NULL, 10) : 0;
	g_layout = argc > 3 ? atoi(argv[3]) : 0;
	size_t	maximum = KIND >= 1 && KIND <= 4 && g_layout == 2 ?
		128UL * 1024 * 1024 :
		(KIND <= 14 || (KIND >= 37 && KIND <= 42)) ? 65536 :
		1024;
	if (g_length > maximum || g_offset > 31 || g_layout < 0 || g_layout > 2)
		return (2);
	int		result = campaign();
	if (!result)
		h_check_redzones();
	if (!result)
		write(1, "OK", 2);
	return (result);
}
