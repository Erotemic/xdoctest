Preload modules before collection
=================================

When a dependency must be initialized before xdoctest collects or imports
the target, pass its importable name with ``--preload-module``. This native CLI
option follows normal Python import semantics and may be repeated; modules
are imported in the order given. In contrast, ``--global-exec`` runs before
each individual doctest, after collection.

.. code:: bash

    python -m xdoctest --preload-module your_package.test_setup your_package all

Only preload modules you trust, since importing a module executes its
top-level code.
