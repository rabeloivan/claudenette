"""Defined inputs from Growing Code 3.0, ordered from examples to
boundaries."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Case:
    """One run of an exercise: description, stdin, arguments and output."""

    description: str
    stdin: str = ''
    arguments: tuple = ()
    output: str = ''


NAMES = (
    'ft_hello_garden', 'ft_garden_name', 'ft_plot_area', 'ft_harvest_total',
    'ft_plant_age', 'ft_water_reminder', 'ft_count_harvest_iterative',
    'ft_count_harvest_recursive', 'ft_seed_inventory',
)


def cases(name: str) -> list[Case]:
    """Return the cases of an exercise."""
    if name == NAMES[0]:
        return [Case('welcome message', output='Hello, Garden Community!\n')]
    if name == NAMES[1]:
        return [
            Case(
                f'garden name {value!r}',
                value + '\n',
                output=(
                    f'Enter garden name: Garden: {value}\nStatus: Growing'
                    ' well!\n'
                ),
            )
            for value in (
                'Community Garden',
                'Rose',
                'Garden 42',
                'Jardim do João',
            )
        ]
    if name == NAMES[2]:
        return [Case(f'plot {a} by {b}, area {a * b}', f'{a}\n{b}\n', output=(
            f'Enter length: Enter width: Plot area: {a * b}\n'))
            for a, b in ((5, 3), (1, 1), (3, 5), (7, 11), (0, 5), (5, 0),
                         (0, 0), (12345, 6789))]
    if name == NAMES[3]:
        return [Case(f'harvests {a}, {b}, {c}, total {a + b + c}',
                     f'{a}\n{b}\n{c}\n', output=(
                         'Day 1 harvest: Day 2 harvest: Day 3 harvest: '
                         f'Total harvest: {a + b + c}\n'))
                for a, b, c in ((5, 8, 3), (1, 2, 4), (0, 0, 0), (9, 0, 0),
                                (0, 9, 0), (0, 0, 9), (12000, 34000, 56000))]
    if name == NAMES[4]:
        return [
            Case(
                f'plant age {age} days',
                f'{age}\n',
                output=(
                    'Enter plant age in days: '
                    + (
                        'Plant is ready to harvest!\n'
                        if age > 60
                        else 'Plant needs more time to grow.\n'
                    )
                ),
            )
            for age in (75, 45, 0, 59, 60, 61, 10000)
        ]
    if name == NAMES[5]:
        return [
            Case(
                f'{days} days since watering',
                f'{days}\n',
                output=(
                    'Days since last watering: '
                    + (
                        'Water the plants!\n'
                        if days > 2
                        else 'Plants are fine\n'
                    )
                ),
            )
            for days in (4, 1, 0, 2, 3, 10000)
        ]
    if name in NAMES[6:8]:
        return [Case(f'count {days} days, then announce harvest', f'{days}\n',
                     output='Days until harvest: ' + ''.join(
                         f'Day {day}\n' for day in range(1, days + 1))
                     + 'Harvest time!\n') for days in (5, 1, 2, 0, 7, 30)]
    if name == NAMES[8]:
        values = [('tomato', 15, 'packets'), ('carrot', 8, 'grams'),
                  ('lettuce', 12, 'area'), ('bean', 0, 'packets'),
                  ('pea', 1, 'grams'), ('melon', 0, 'area'),
                  ('sunflower', 123456, 'packets'), ('pumpkin', 5, 'boxes'),
                  ('tomato', 3, 'PACKETS'), ('carrot', 2, '')]
        result = []
        for seed, quantity, unit in values:
            endings = {'packets': f'{quantity} packets available',
                       'grams': f'{quantity} grams total',
                       'area': f'covers {quantity} square meters'}
            output = (f'{seed.capitalize()} seeds: {endings[unit]}\n'
                      if unit in endings else 'Unknown unit type\n')
            result.append(
                Case(
                    f'seed inventory ({seed!r}, {quantity}, {unit!r})',
                    arguments=(seed, quantity, unit),
                    output=output,
                )
            )
        return result
    raise ValueError(f'Unknown function {name}')
