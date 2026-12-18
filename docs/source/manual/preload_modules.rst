Preload modules before collection
=================================

When a dependency must be initialized before xdoctest collects or imports
the target, pass one or more importable names with ``--preload-module``. This
native CLI option may be repeated; modules are imported in the order given,
using normal Python import semantics. Use ``--`` to end the module list
before the positional target and command. In contrast, ``--global-exec`` runs
before each individual doctest, after collection.

.. code:: bash

    python -m xdoctest --preload-module your_package.test_setup your_package.fixtures -- your_package all

Only preload modules you trust, since importing a module executes its
top-level code.
