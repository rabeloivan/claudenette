/* Subject 19.3: constructors return NULL on allocation failure; allocated
* partial results must be freed. Each run first measures a successful call,
* then fails every allocation position without assuming an implementation's
* allocation count. Callback allocation is outside ft_lstmap's own contract. */
#include <stdlib.h>
#include <unistd.h>
#include "../free_tracker.h"
#include "refs/libft_ref.h"

#if defined(TEST_FT_STRMAPI)

static char	identity(unsigned int i, char c)
{
	(void)i;
	return (c);
}
#endif

#if defined(TEST_FT_LSTMAP)

static void	*copy_content(void *content)
{
	int	*copy;

	h_alloc_pause(1);
	copy = malloc(sizeof(int));
	h_alloc_pause(0);
	if (copy)
		*copy = *(int *)content + 1;
	return (copy);
}
#endif

static void	*construct(void)
{
#if defined(TEST_FT_CALLOC)
	return (ft_calloc(8, 4));
#elif defined(TEST_FT_STRDUP)
	return (ft_strdup("allocation campaign"));
#elif defined(TEST_FT_SUBSTR)
	return (ft_substr("allocation campaign", 2, 8));
#elif defined(TEST_FT_STRJOIN)
	return (ft_strjoin("allocation", " campaign"));
#elif defined(TEST_FT_STRTRIM)
	return (ft_strtrim("  allocation campaign  ", " "));
#elif defined(TEST_FT_SPLIT)
	return (ft_split("alpha beta gamma delta", ' '));
#elif defined(TEST_FT_ITOA)
	return (ft_itoa(-2147483647 - 1));
#elif defined(TEST_FT_STRMAPI)
	return (ft_strmapi("allocation campaign", identity));
#elif defined(TEST_FT_LSTNEW)
	return (ft_lstnew(NULL));
#elif defined(TEST_FT_LSTMAP)
	int		values[3] = {1, 2, 3};
	t_list	nodes[3] = {
	{&values[0], &nodes[1]}, {&values[1], &nodes[2]}, {&values[2], NULL}};

	return (ft_lstmap(nodes, copy_content, free));
#endif
}

static int	release(void *result)
{
#if defined(TEST_FT_SPLIT)
	char	**parts = result;
	int		i = 0;

	while (parts[i] && i < 16)
	{
		if (!h_alloc_owned(parts[i]))
			return (h_not_malloced("element ", i, " of the array"));
		free(parts[i++]);
	}
	if (i == 16)
		return (h_fact("no NULL in the first ", i, " elements"));
#elif defined(TEST_FT_LSTMAP)
	t_list	*node = result;
	t_list	*next;
	int		count = 0;
	while (node && count++ < 16)
	{
		if (!h_alloc_owned(node) || !h_alloc_owned(node->content))
			return (h_not_malloced("node ", count - 1,
					" of the list or its content"));
		next = node->next;
		free(node->content);
		free(node);
		node = next;
	}
	if (node)
		return (h_fact("the list does not end after ", count - 1, " nodes"));
	return (1);
#endif
	free(result);
	return (1);
}

int	main(void)
{
	void	*result;
	long	attempts;
	long	fail_at;

	h_alloc_begin(-1);
	result = construct();
	attempts = h_alloc_attempts();
	h_alloc_stop();
	if (!result)
		return (h_say("returned NULL although no malloc call failed"), 0);
	if (!h_alloc_owned(result))
		return (h_say("the returned pointer" H_NOT_MALLOCED), 0);
	if (attempts < 1 || attempts > 128)
		return (h_fact("calls to malloc: ", attempts, ""), 0);
	if (!release(result))
		return (0);
	if (h_alloc_live())
		return (h_fact("blocks still allocated after freeing the result: ",
				h_alloc_live(), ""), 0);
	fail_at = 0;
	while (fail_at < attempts)
	{
		h_alloc_begin(fail_at++);
		result = construct();
		h_alloc_stop();
		if (result)
			return (h_fact("when malloc call ", fail_at,
					" failed, the returned pointer was not NULL"), 0);
		if (h_alloc_live())
		{
			h_fact("when malloc call ", fail_at, " failed, blocks not freed: ");
			return (h_say_number(h_alloc_live()), 0);
		}
		h_check_redzones();
	}
	h_check_redzones();
	write(1, "OK", 2);
	return (0);
}
